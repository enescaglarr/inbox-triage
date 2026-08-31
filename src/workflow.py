import json
import logging
from datetime import datetime
from typing import Callable, Dict, List, Optional

from .utils import (
    authenticate_gmail, fetch_emails_for_date_range, fetch_emails_for_time_range, 
    determine_time_range, club_threads_together, classify_thread_with_llm, 
    apply_colored_label, draft_response_with_llm, save_gmail_draft, save_status, 
    generate_daily_summary, resolve_slot, classify_threads_batch
)
from .llm_providers import current_provider, set_rate_limit_observer
from .config import SKIP_PROCESSED, CLASSIFY_BATCH_SIZE
from . import processed_log
from .cloud_storage import save_summary_to_s3


def _noop_progress(event: str, payload: Dict) -> None:
    """Default progress sink: does nothing."""
    pass


def process_email_workflow_by_time(slot: Optional[str] = None,
                                   progress: Optional[Callable[[str, Dict], None]] = None,
                                   apply_changes: bool = True,
                                   allow_interactive: bool = True) -> Dict:
    """
    Time-aware workflow: determines the time range for a run slot and processes emails.
    
    Schedule:
    - morning (9am): Process 5pm yesterday to 9am today  
    - afternoon (2pm): Process 9am to 2pm today
    - evening (5pm): Process 2pm to 5pm today
    
    Args:
        slot: 'morning' | 'afternoon' | 'evening'. None derives it from the current
              time, which is what the scheduled cron runs do.
        progress: Optional callback(event, payload) used by the web simulator to
              stream each step as it happens.
        apply_changes: When False, classification and summarisation still run but
              nothing is written back to Gmail (no labels, no drafts).
        allow_interactive: When False, a missing or unrefreshable OAuth token
              raises instead of opening a browser. Headless runners (Lambda)
              must pass False.
    """
    
    progress = progress or _noop_progress
    
    # Surface rate-limit waits, so a pause reads as "waiting" rather than "stuck"
    set_rate_limit_observer(lambda prov, wait, attempt, total: progress('rate_limited', {
        'provider': prov, 'wait': round(wait, 1), 'attempt': attempt, 'total': total
    }))
    
    logging.info(f"Starting time-based email workflow using {current_provider().upper()}")
    progress('start', {'provider': current_provider(), 'apply_changes': apply_changes})
    
    # Initialize Gmail service
    progress('auth', {'message': 'Authenticating with Gmail'})
    gmail_service = authenticate_gmail(allow_interactive=allow_interactive)
    
    # Determine time range for the requested (or current) slot
    start_datetime, end_datetime = determine_time_range(slot)
    resolved_slot = slot or resolve_slot(datetime.now())
    
    # Create time-based identifier for status file
    now = datetime.now()
    time_period = f"{now.strftime('%Y-%m-%d')}_{now.hour:02d}h"
    
    # Status tracking
    status_dict = {
        'time_period': time_period,
        'slot': resolved_slot,
        'start_datetime': start_datetime,
        'end_datetime': end_datetime,
        'processed_threads': {},
        'summary': {
            'total_threads': 0,
            'total_emails': 0,
            'categories': {'urgent': 0, 'important': 0, 'promotions': 0},
            'responses_drafted': 0,
            'skipped': 0,
            'classification_failures': 0,
            'already_processed': 0,
            'errors': []
        }
    }
    
    progress('range', {
        'slot': resolved_slot,
        'start_datetime': start_datetime,
        'end_datetime': end_datetime
    })
    
    try:
        # Step 1: Fetch emails for time range
        logging.info("Fetching emails for time range...")
        emails = fetch_emails_for_time_range(gmail_service, start_datetime, end_datetime)
        progress('fetched', {'count': len(emails)})
        
        if not emails:
            logging.info("No emails to process in this time range")
            progress('done', {'empty': True})
            return status_dict
        
        # Continue with existing workflow...
        return process_emails_workflow_core(
            gmail_service, emails, status_dict,
            progress=progress, apply_changes=apply_changes
        )
        
    except Exception as e:
        logging.error(f"Workflow error: {e}")
        status_dict['summary']['errors'].append(str(e))
        progress('error', {'message': str(e)})
        return status_dict
    finally:
        set_rate_limit_observer(None)


def process_email_workflow(date: str) -> Dict:
    """
    Date-based workflow: Fetch emails for entire date (backward compatibility)
    """
    
    logging.info(f"Starting email workflow for {date} using {current_provider().upper()}")
    
    # Initialize Gmail service
    gmail_service = authenticate_gmail()
    
    # Status tracking
    status_dict = {
        'date': date,
        'processed_threads': {},
        'summary': {
            'total_threads': 0,
            'total_emails': 0,
            'categories': {'urgent': 0, 'important': 0, 'promotions': 0},
            'responses_drafted': 0,
            'errors': []
        }
    }
    
    try:
        # Step 1: Fetch all emails for the date
        logging.info("Fetching emails...")
        emails = fetch_emails_for_date_range(gmail_service, date)
        
        if not emails:
            logging.info("No emails to process")
            return status_dict
        
        return process_emails_workflow_core(gmail_service, emails, status_dict)
        
    except Exception as e:
        logging.error(f"Workflow error: {e}")
        status_dict['summary']['errors'].append(str(e))
        return status_dict



def _classify_all(threads: Dict, progress: Callable) -> Dict[str, Dict]:
    """Classify every thread, in batches when CLASSIFY_BATCH_SIZE allows it.

    Returns thread_id -> classification. A classification that raises is
    captured as a failed one so the caller still gets an entry for every
    thread and can report the failure rather than crashing the run.
    """
    items = list(threads.items())
    size = max(1, CLASSIFY_BATCH_SIZE)
    results = {}

    for start in range(0, len(items), size):
        chunk = items[start:start + size]

        if size > 1:
            progress('classifying', {
                'from': start + 1, 'to': start + len(chunk), 'total': len(items)
            })

        try:
            outcomes = classify_threads_batch([data for _, data in chunk])
        except Exception as e:
            logging.error(f"Classification call failed for a batch: {e}")
            outcomes = [{
                'label': 'important', 'priority': 'medium', 'requires_response': False,
                'tasks': ['apply_label'], 'reasoning': 'Fallback due to error',
                'content_summary': 'Classification failed - manual review needed',
                'failed': True, 'error': str(e),
            } for _ in chunk]

        for (thread_id, _), outcome in zip(chunk, outcomes):
            results[thread_id] = outcome

    return results


def process_emails_workflow_core(gmail_service, emails: List[Dict], status_dict: Dict,
                                 progress: Optional[Callable[[str, Dict], None]] = None,
                                 apply_changes: bool = True) -> Dict:
    """Core email processing logic shared by both time and date workflows."""
    
    progress = progress or _noop_progress
    
    # Threads handled on an earlier run, so a repeat does not draft twice
    seen = processed_log.load() if (SKIP_PROCESSED and apply_changes) else {}
    
    # Step 2: Club emails into threads
    logging.info("Organizing into threads...")
    threads = club_threads_together(emails)
    progress('threads', {'count': len(threads)})
    
    # Step 3: Process each thread
    logging.info(f"Processing {len(threads)} threads with {current_provider().upper()}...")
    
    # Classification is the only step that can be batched: labelling and
    # drafting are per-thread Gmail calls either way.
    classifications = _classify_all(threads, progress)
    
    for i, (thread_id, thread_data) in enumerate(threads.items(), 1):
        logging.info(f"Thread {i}/{len(threads)}: {thread_data['subject'][:60]}...")
        progress('thread_start', {
            'index': i,
            'total': len(threads),
            'subject': thread_data['subject'],
            'messages': thread_data['total_messages']
        })
        
        try:
            classification = classifications[thread_id]
            
            category = classification['label']
            requires_response = classification['requires_response']
            classification_failed = classification.get('failed', False)
            
            if classification_failed:
                # The LLM call didn't succeed; this label is a fallback, not a
                # judgement. Say so rather than reporting it like a real result.
                logging.warning(
                    f"Classification FELL BACK to {category.upper()} "
                    f"(reason: {classification.get('error', 'unknown')})"
                )
                status_dict['summary'].setdefault('classification_failures', 0)
                status_dict['summary']['classification_failures'] += 1
            else:
                logging.info(f"Category: {category.upper()}, Priority: {classification['priority']}, Needs response: {requires_response}")
            logging.debug(f"Reasoning: {classification['reasoning']}")
            
            # Skip emails marked as 'skip' - completely exclude from all processing
            if category == 'skip':
                logging.info("Skipping email - excluded from labeling and summary")
                status_dict['summary']['skipped'] = status_dict['summary'].get('skipped', 0) + 1
                progress('thread_done', {
                    'index': i,
                    'total': len(threads),
                    'subject': thread_data['subject'],
                    'category': 'skip',
                    'priority': classification['priority'],
                    'reasoning': classification['reasoning'],
                    'actions': [],
                    'skipped': True
                })
                continue
            
            # Skip work already done for this thread with this same category.
            # A re-classified thread still gets the new label applied.
            if processed_log.already_done(seen, thread_id, category):
                logging.info("Already handled on an earlier run; not repeating")
                status_dict['summary'].setdefault('already_processed', 0)
                status_dict['summary']['already_processed'] += 1
                progress('thread_done', {
                    'index': i, 'total': len(threads),
                    'subject': thread_data['subject'],
                    'category': category, 'priority': classification['priority'],
                    'reasoning': classification['reasoning'],
                    'actions': [], 'skipped': False,
                    'classification_failed': classification_failed,
                    'already_processed': True,
                })
                continue
            
            # Execute actions
            actions_taken = []
            generated_content = {}
            
            # Apply colored label for valid categories
            if apply_changes:
                if apply_colored_label(gmail_service, thread_id, category):
                    actions_taken.append('applied_label')
            
            # Draft response if needed
            if requires_response and 'draft_response' in classification['tasks']:
                logging.info("Drafting response...")
                draft = draft_response_with_llm(thread_data)
                generated_content['draft'] = draft
                
                if apply_changes:
                    if save_gmail_draft(gmail_service, thread_id, draft, thread_data['subject']):
                        actions_taken.append('drafted_response')
                        status_dict['summary']['responses_drafted'] += 1
                else:
                    actions_taken.append('drafted_response_preview')
                    status_dict['summary']['responses_drafted'] += 1
            
            # Extract sender from first message  
            sender = 'Unknown'
            if thread_data['messages']:
                first_msg = thread_data['messages'][0]
                sender = first_msg.get('from', 'Unknown')
            
            # Update status
            status_dict['processed_threads'][thread_id] = {
                'subject': thread_data['subject'],
                'category': category,
                'priority': classification['priority'],
                'total_messages': thread_data['total_messages'],
                'requires_response': requires_response,
                'actions_taken': actions_taken,
                'generated_content': generated_content,
                'participants': thread_data['participants'],
                'sender': sender,  # Store extracted sender
                'content_summary': classification.get('content_summary', 'No summary available'),
                'classification_failed': classification_failed,
                'processed_at': datetime.now().isoformat()
            }
            
            # Update summary stats
            status_dict['summary']['total_threads'] += 1
            status_dict['summary']['total_emails'] += thread_data['total_messages']
            status_dict['summary']['categories'][category] += 1
            
            if SKIP_PROCESSED and apply_changes:
                processed_log.record(seen, thread_id, category,
                                     drafted='drafted_response' in actions_taken)
            
            logging.info(f"Thread processed successfully")
            progress('thread_done', {
                'index': i,
                'total': len(threads),
                'subject': thread_data['subject'],
                'sender': sender,
                'category': category,
                'priority': classification['priority'],
                'reasoning': classification['reasoning'],
                'content_summary': classification.get('content_summary', ''),
                'requires_response': requires_response,
                'draft': generated_content.get('draft', ''),
                'actions': actions_taken,
                'skipped': False,
                'classification_failed': classification_failed
            })
            
        except Exception as e:
            error_msg = f"Error processing thread {thread_id}: {e}"
            logging.error(f"Error: {error_msg}")
            status_dict['summary']['errors'].append(error_msg)
            progress('thread_error', {
                'index': i,
                'total': len(threads),
                'subject': thread_data['subject'],
                'message': str(e)
            })
    
    if SKIP_PROCESSED and apply_changes:
        processed_log.save(seen)
    
    # Generate executive summary with LLM
    logging.info("Generating executive summary...")
    progress('summarizing', {'threads': status_dict['summary']['total_threads']})
    executive_summary_json = generate_daily_summary(status_dict)
    status_dict['executive_summary'] = executive_summary_json
    
    # Save final status with summary locally (will be uploaded to S3 by main.py)
    logging.info("Saving status locally...")
    json_filename = save_status(status_dict.get('date', status_dict.get('time_period', 'unknown')), status_dict)
    status_dict['local_json_file'] = json_filename
    
    # Log executive summary for debugging
    logging.info("Executive summary generated successfully")
    logging.debug(f"Summary details: {json.dumps(executive_summary_json, indent=2)}")
    progress('done', {'empty': False})
    
    return status_dict


def analyze_results(date: str) -> None:
    """Load and display executive summary for a date."""
    try:
        filename = f"email_status_{date}.json"
        with open(filename, 'r') as f:
            status = json.load(f)
        
        # Display executive summary if available
        if 'executive_summary' in status:
            logging.info("Executive summary found")
            logging.info(status['executive_summary'])
        else:
            # Fallback to basic analysis
            summary = status['summary']
            
            logging.info(f"Email Analysis for {date}")
            logging.info(f"Total threads: {summary['total_threads']}, Total emails: {summary['total_emails']}")
            
            logging.info(f"Categories breakdown:")
            for category, count in summary['categories'].items():
                percentage = (count / summary['total_threads']) * 100 if summary['total_threads'] > 0 else 0
                logging.info(f"  {category.title()}: {count} ({percentage:.1f}%)")
            
            logging.info(f"Responses drafted: {summary['responses_drafted']}")
            
            if summary['errors']:
                logging.warning(f"Errors encountered: {len(summary['errors'])}")

    except FileNotFoundError:
        logging.error(f"No status file found for {date}")
    except Exception as e:
        logging.error(f"Error analyzing results: {e}")


def save_summary_report(date: str) -> None:
    """Save executive summary to a text file."""
    try:
        filename = f"email_status_{date}.json"
        with open(filename, 'r') as f:
            status = json.load(f)
        
        if 'executive_summary' in status:
            summary_filename = f"daily_summary_{date}.md"
            with open(summary_filename, 'w') as f:
                f.write(status['executive_summary'])
            logging.info(f"Executive summary saved to {summary_filename}")
        else:
            logging.warning("No executive summary found in status file")
            
    except Exception as e:
        logging.error(f"Error saving summary report: {e}")
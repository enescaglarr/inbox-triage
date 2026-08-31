"""Local entry point.

Runs one slot of the pipeline (the slot is derived from the current time) and
prints the summary. Use this to authorize Gmail the first time, and to run the
pipeline by hand from your own machine.

The scheduled AWS runs go through lambda_function.py instead.

Run with:  python main.py
"""

import logging
import os
import sys
from datetime import datetime

# Add src to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import config so .env is loaded before anything reads it
from src import config
from src.config import ENABLE_S3_ARCHIVE
from src.workflow import process_email_workflow_by_time
from src.reporting import format_summary
from src.cloud_storage import (
    setup_logging, cleanup_and_notify_success,
    handle_error_and_notify
)


def main():
    """Run one slot from the local machine."""

    # Setup logging first
    current_time = datetime.now()
    time_period = f"{current_time.strftime('%Y-%m-%d')}_{current_time.hour:02d}h"
    log_filename = setup_logging(time_period)

    logging.info("Starting Gmail organizer")

    try:
        # The slot is derived from the current time; see determine_time_range()
        results = process_email_workflow_by_time()

        report = format_summary(results)
        logging.info("Run summary:\n%s", report)
        print()
        print(report)

        if ENABLE_S3_ARCHIVE:
            # Archive to S3, notify over SNS, and clean up the local log/JSON
            if cleanup_and_notify_success(results, time_period, log_filename):
                logging.info("Run archived to S3 and notifications sent")
            else:
                logging.error("Failed to archive the run to S3 or send notifications")
        else:
            logging.info("S3 archiving disabled (ENABLE_S3_ARCHIVE=false)")

    except Exception as e:
        logging.error(f"Run failed: {e}")
        if ENABLE_S3_ARCHIVE:
            handle_error_and_notify(e, time_period, log_filename)
        raise


if __name__ == "__main__":
    main()

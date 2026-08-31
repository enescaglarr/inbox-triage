# Gmail Organizer Configuration
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    # Load .env from the project root (parent of src/)
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    # Not installed in the Lambda package - there the function's own
    # environment variables carry the configuration.
    pass


# API Keys and Credentials (read from .env - never hardcode these)
GROQ_API_KEY = os.environ.get('GROQ_API_KEY', '')
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')
AWS_ACCESS_KEY_ID = os.environ.get('AWS_ACCESS_KEY_ID', '')
AWS_SECRET_ACCESS_KEY = os.environ.get('AWS_SECRET_ACCESS_KEY', '')

# LLM Provider Selection
LLM_PROVIDER = os.environ.get('LLM_PROVIDER', 'ollama')  # Options: 'bedrock', 'ollama', 'groq', 'gemini'

# Timezone - all scheduling, filtering and prompt timestamps use this
TIMEZONE = os.environ.get('TIMEZONE', 'Europe/Istanbul')
TZ_LABEL = os.environ.get('TZ_LABEL', 'TRT')

# AWS Configuration
AWS_REGION = os.environ.get('AWS_REGION', 'us-east-1')
BEDROCK_REGION = os.environ.get('BEDROCK_REGION', 'us-east-1')
MODEL_ID = os.environ.get('BEDROCK_MODEL_ID', 'us.meta.llama3-3-70b-instruct-v1:0')

# AWS S3 Configuration
S3_BUCKET = os.environ.get('S3_BUCKET', 'gmail-organizer')
S3_LOGS_PREFIX = os.environ.get('S3_LOGS_PREFIX', 'logs/')
S3_SUMMARIES_PREFIX = os.environ.get('S3_SUMMARIES_PREFIX', 'summaries/')

# AWS SNS Configuration
SNS_TOPIC_ARN = os.environ.get('SNS_TOPIC_ARN', '')

# Ollama Configuration
OLLAMA_BASE_URL = os.environ.get('OLLAMA_BASE_URL', 'http://localhost:11434')
OLLAMA_MODEL = os.environ.get('OLLAMA_MODEL', 'llama3.1:latest')

# Groq Configuration (OpenAI-compatible chat completions endpoint)
GROQ_BASE_URL = os.environ.get('GROQ_BASE_URL', 'https://api.groq.com/openai/v1')
GROQ_MODEL = os.environ.get('GROQ_MODEL', 'openai/gpt-oss-120b')
# gpt-oss models reason before answering and those tokens come out of the same
# budget as the answer. 'low' is plenty for classification and keeps responses
# fast; set it empty to omit the parameter for models that don't accept it.
GROQ_REASONING_EFFORT = os.environ.get('GROQ_REASONING_EFFORT', 'low')

# Google Gemini Configuration
GEMINI_BASE_URL = os.environ.get('GEMINI_BASE_URL', 'https://generativelanguage.googleapis.com/v1beta')
GEMINI_MODEL = os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash-lite')
# Gemini 2.5 models reason before answering and those tokens count against the
# output budget. 0 disables thinking so the whole budget goes to the answer.
GEMINI_THINKING_BUDGET = int(os.environ.get('GEMINI_THINKING_BUDGET', '0'))

# Gmail API Configuration
SCOPES = ['https://www.googleapis.com/auth/gmail.modify']
CREDENTIALS_FILE = os.environ.get('CREDENTIALS_FILE', 'credentials.json')
TOKEN_FILE = os.environ.get('TOKEN_FILE', 'token.json')
# Legacy pickle token from earlier versions; migrated to TOKEN_FILE on first read
LEGACY_TOKEN_FILE = os.environ.get('LEGACY_TOKEN_FILE', 'token.pickle')

# Where the OAuth token lives: 'file' locally, 'ssm' on Lambda (whose disk is
# wiped between invocations, so a refreshed token has to be written somewhere).
TOKEN_STORE = os.environ.get('TOKEN_STORE', 'file')
SSM_TOKEN_PARAMETER = os.environ.get('SSM_TOKEN_PARAMETER', '/gmail-organizer/oauth-token')

# Directory for the per-run status JSON. Lambda can only write to /tmp.
STATUS_DIR = os.environ.get('STATUS_DIR', '.')

# How many threads to classify per LLM call. 1 keeps one request per email;
# higher values send the shared instructions once for the whole group, which
# is what makes a tight per-minute quota workable. A batch that comes back
# malformed falls back to one-at-a-time, so accuracy never depends on this.
CLASSIFY_BATCH_SIZE = int(os.environ.get('CLASSIFY_BATCH_SIZE', '1'))

# Log of threads already handled, so a repeated run does not label or draft
# twice. Set SKIP_PROCESSED=false to turn the guard off.
SKIP_PROCESSED = os.environ.get('SKIP_PROCESSED', 'true').lower() == 'true'
PROCESSED_LOG_FILE = os.environ.get('PROCESSED_LOG_FILE', '.processed_threads.json')
PROCESSED_LOG_PARAMETER = os.environ.get('PROCESSED_LOG_PARAMETER',
                                         '/gmail-organizer/processed-threads')
PROCESSED_LOG_RETENTION_DAYS = int(os.environ.get('PROCESSED_LOG_RETENTION_DAYS', '7'))

# Archiving the run to S3 is optional - turn it off to stay entirely within
# the always-free AWS allowances.
ENABLE_S3_ARCHIVE = os.environ.get('ENABLE_S3_ARCHIVE', 'true').lower() == 'true'

# Email Classification - 3 Categories + Skip Option
EMAIL_LABELS = ['urgent', 'important', 'promotions', 'skip']
PRIORITY_LEVELS = ['high', 'medium', 'low']
THREAD_STATUS = ['needs-reply', 'follow-up', 'closed']
POSSIBLE_ACTIONS = ['apply_label', 'draft_response']


# Label Colors for Gmail - Using Gmail's predefined color palette
LABEL_COLORS = {
    'urgent': {
        'backgroundColor': '#cc3a21',     # Gmail's predefined red
        'textColor': '#ffffff'
    },
    'important': {
        'backgroundColor': '#ffad47',     # Gmail's predefined orange
        'textColor': '#ffffff'  
    },
    'promotions': {
        'backgroundColor': '#666666',     # Gmail's predefined grey
        'textColor': '#ffffff'
    }
}

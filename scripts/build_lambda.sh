#!/usr/bin/env bash
#
# Build the Lambda deployment package.
#
# Dependencies are downloaded as Linux wheels regardless of the machine you run
# this on, so building from macOS produces a package that works in Lambda.
#
# Usage:  ./scripts/build_lambda.sh
# Output: build/gmail-organizer-lambda.zip
#
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$PROJECT_ROOT/build"
STAGE_DIR="$BUILD_DIR/package"
ZIP_PATH="$BUILD_DIR/gmail-organizer-lambda.zip"

PYTHON_VERSION="3.12"
# Match this to the Lambda function's architecture:
#   x86_64  -> manylinux2014_x86_64
#   arm64   -> manylinux2014_aarch64
PLATFORM="${LAMBDA_PLATFORM:-manylinux2014_x86_64}"

echo "==> Cleaning $BUILD_DIR"
rm -rf "$BUILD_DIR"
mkdir -p "$STAGE_DIR"

echo "==> Installing dependencies for $PLATFORM / Python $PYTHON_VERSION"
# boto3 is already present in the Lambda runtime, and Flask is only used by the
# local simulator, so neither goes into the package.
pip install \
  --target "$STAGE_DIR" \
  --platform "$PLATFORM" \
  --python-version "$PYTHON_VERSION" \
  --implementation cp \
  --only-binary=:all: \
  --upgrade \
  --quiet \
  requests==2.34.2 \
  pytz==2026.3.post1 \
  google-api-python-client==2.199.0 \
  google-auth==2.57.0 \
  google-auth-httplib2==0.4.2

echo "==> Adding application code"
cp "$PROJECT_ROOT/lambda_function.py" "$STAGE_DIR/"
mkdir -p "$STAGE_DIR/src"
cp "$PROJECT_ROOT"/src/*.py "$STAGE_DIR/src/"

# python-dotenv is deliberately not packaged: Lambda gets its settings from the
# function's own environment variables, and config.py handles its absence.

echo "==> Stripping test and cache directories"
find "$STAGE_DIR" -type d -name "__pycache__" -prune -exec rm -rf {} + 2>/dev/null || true
find "$STAGE_DIR" -type d -name "tests" -prune -exec rm -rf {} + 2>/dev/null || true
find "$STAGE_DIR" -type f -name "*.pyc" -delete 2>/dev/null || true
# .dist-info is kept on purpose: some google libraries read their version
# through importlib.metadata and break without it.

echo "==> Zipping"
(cd "$STAGE_DIR" && zip -q -r "$ZIP_PATH" .)

SIZE=$(du -h "$ZIP_PATH" | cut -f1)
echo
echo "Built $ZIP_PATH ($SIZE)"
echo
echo "Upload it with:"
echo "  aws lambda update-function-code \\"
echo "    --function-name gmail-organizer \\"
echo "    --zip-file fileb://$ZIP_PATH"
echo
echo "If the zip is over 50 MB, upload via S3 instead:"
echo "  aws s3 cp $ZIP_PATH s3://YOUR-BUCKET/gmail-organizer-lambda.zip"
echo "  aws lambda update-function-code --function-name gmail-organizer \\"
echo "    --s3-bucket YOUR-BUCKET --s3-key gmail-organizer-lambda.zip"

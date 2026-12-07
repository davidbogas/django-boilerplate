#!/bin/bash
set -e

echo "🚀 Starting devcontainer setup..."

# A new volume is created owned by root: give Claude Code's data folder to the user
sudo chown -R "$(id -u):$(id -g)" "$HOME/.claude"

# Update system and install required packages
echo "📦 Installing system packages..."
sudo apt-get update
sudo apt-get install -y postgresql-client libpq-dev python3-dev build-essential wget

# Install Python requirements
echo "🐍 Installing Python requirements..."
pip install -r requirements/dev.txt

# Headless Chromium, to check pages in a real browser (scripts or tests with
# Playwright). Ubuntu's chromium package is a snap, which does not run here.
echo "🌐 Installing Playwright and Chromium..."
pip install playwright==1.65.3
python -m playwright install --with-deps chromium  # Its system packages with sudo
sudo ln -sf "$(python -c 'from playwright.sync_api import sync_playwright
with sync_playwright() as p: print(p.chromium.executable_path)')" /usr/local/bin/chromium

echo ""
echo "🎉 Devcontainer setup completed successfully!"

# Show extension installation message if code command is available
if command -v code >/dev/null 2>&1; then
    echo ""
    echo "🔌 OPTIONAL EXTENSIONS:"
    echo "   You may want to install extra VS Code extensions by running:"
    echo "   bash .devcontainer/install-extensions.sh"
fi
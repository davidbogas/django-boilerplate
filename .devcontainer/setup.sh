#!/bin/bash
set -e

echo "🚀 Starting devcontainer setup..."

# Update system and install required packages
echo "📦 Installing system packages..."
sudo apt-get update
sudo apt-get install -y postgresql-client libpq-dev python3-dev build-essential wget

# Install Python requirements
echo "🐍 Installing Python requirements..."
pip install -r requirements/dev.txt

echo ""
echo "🎉 Devcontainer setup completed successfully!"

# Show extension installation message if code command is available
if command -v code >/dev/null 2>&1; then
    echo ""
    echo "🔌 OPTIONAL EXTENSIONS:"
    echo "   You may want to install extra VS Code extensions by running:"
    echo "   bash .devcontainer/install-extensions.sh"
fi
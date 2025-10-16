#!/bin/bash

echo "🔌 Downloading and installing extensions from Microsoft Marketplace..."

# Function to download extension from Microsoft Marketplace
download_extension() {
    local publisher=$1
    local extension=$2
    
    echo "📥 Downloading ${publisher}.${extension}..."
    
    # Create extensions directory
    mkdir -p /tmp/extensions
    
    # Download extension
    wget -q -O "/tmp/${publisher}.${extension}.vsix" "https://marketplace.visualstudio.com/_apis/public/gallery/publishers/${publisher}/vsextensions/${extension}/latest/vspackage"
    
    # Decompress (Microsoft marketplace returns gzipped files)
    gunzip -c "/tmp/${publisher}.${extension}.vsix" > "/tmp/extensions/${extension}.vsix"
    
    # Remove compressed version
    rm -f "/tmp/${publisher}.${extension}.vsix"
    
    echo "✅ ${publisher}.${extension} downloaded"
}

# Check if code command is available
if ! command -v code >/dev/null 2>&1; then
    echo "❌ Code command not available"
    exit 1
fi

# Download extensions from Microsoft Marketplace
echo "📥 Downloading extensions from Microsoft Marketplace..."
download_extension "batisteo" "vscode-django"
download_extension "shamanu4" "django-intellisense"

echo "🔌 Installing downloaded extensions..."

extensions_dir="/tmp/extensions"

if [ ! -d "$extensions_dir" ]; then
    echo "❌ No extensions directory found at $extensions_dir"
    exit 1
fi

if [ ! "$(ls -A $extensions_dir)" ]; then
    echo "ℹ️  No extensions to install"
    exit 0
fi

# Install each extension
installed_count=0
for vsix_file in "$extensions_dir"/*.vsix; do
    if [ -f "$vsix_file" ]; then
        extension_name=$(basename "$vsix_file" .vsix)
        echo "Installing $extension_name..."
        
        if code --install-extension "$vsix_file"; then
            rm -f "$vsix_file"
            ((installed_count++))
            echo "✅ $extension_name installed successfully"
        else
            echo "❌ Failed to install $extension_name"
        fi
    fi
done

# Clean up empty directory
if [ $installed_count -gt 0 ]; then
    rmdir "$extensions_dir" 2>/dev/null || true
    echo ""
    echo "🎉 Successfully installed $installed_count extension(s)!"
else
    echo "❌ No extensions were installed"
fi
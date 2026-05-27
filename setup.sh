#!/bin/bash
set -e

echo "================================================"
echo "  Job Application Agent - Setup Script"
echo "================================================"
echo ""

# Detect OS
OS="$(uname -s)"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

print_status() {
    echo -e "${GREEN}✓${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
}

print_error() {
    echo -e "${RED}✗${NC} $1"
}

# Step 1: Install system dependencies for WeasyPrint (PDF generation)
echo "Step 1: Installing system dependencies for PDF generation..."
echo ""

if [[ "$OS" == "Darwin" ]]; then
    # macOS
    if command -v brew &> /dev/null; then
        if brew list pango &> /dev/null && brew list glib &> /dev/null; then
            print_status "pango and glib already installed"
        else
            echo "Installing pango and glib via Homebrew..."
            brew install pango glib
            print_status "pango and glib installed"
        fi
    else
        print_error "Homebrew not found. Please install Homebrew first:"
        echo "  /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""
        echo ""
        echo "Then run this script again."
        exit 1
    fi
elif [[ "$OS" == "Linux" ]]; then
    # Linux
    if command -v apt-get &> /dev/null; then
        echo "Installing dependencies via apt-get..."
        sudo apt-get update
        sudo apt-get install -y libpango-1.0-0 libpangocairo-1.0-0 libglib2.0-0 libgdk-pixbuf2.0-0 libffi-dev shared-mime-info
        print_status "System dependencies installed"
    elif command -v dnf &> /dev/null; then
        echo "Installing dependencies via dnf..."
        sudo dnf install -y pango glib2 gdk-pixbuf2 libffi-devel shared-mime-info
        print_status "System dependencies installed"
    elif command -v pacman &> /dev/null; then
        echo "Installing dependencies via pacman..."
        sudo pacman -S --noconfirm pango glib2 gdk-pixbuf2 libffi shared-mime-info
        print_status "System dependencies installed"
    else
        print_warning "Could not detect package manager. Please install manually:"
        echo "  - pango"
        echo "  - glib"
        echo "  - gdk-pixbuf"
    fi
else
    print_warning "Unsupported OS: $OS. Please install pango and glib manually."
fi
echo ""

# Step 2: Create Python virtual environment
echo "Step 2: Setting up Python virtual environment..."
echo ""

if [ -d "venv" ]; then
    print_status "Virtual environment already exists"
else
    python3 -m venv venv
    print_status "Virtual environment created"
fi

# Activate virtual environment
source venv/bin/activate
print_status "Virtual environment activated"
echo ""

# Step 3: Install Python dependencies
echo "Step 3: Installing Python dependencies..."
echo ""
pip install --upgrade pip -q
pip install -r requirements.txt -q
print_status "Python dependencies installed"
echo ""

# Step 4: Copy example configuration files if they don't exist
echo "Step 4: Setting up configuration files..."
echo ""

if [ ! -f ".env" ]; then
    cp .env.example .env
    print_status "Created .env from .env.example"
else
    print_status ".env already exists"
fi

if [ ! -f "cv/base_cv.md" ]; then
    cp cv/example_cv.md cv/base_cv.md
    print_status "Created cv/base_cv.md from example"
else
    print_status "cv/base_cv.md already exists"
fi

if [ ! -f "config/candidate_profile.yaml" ]; then
    if [ -f "config/candidate_profile.example.yaml" ]; then
        cp config/candidate_profile.example.yaml config/candidate_profile.yaml
        print_status "Created config/candidate_profile.yaml from example"
    fi
else
    print_status "config/candidate_profile.yaml already exists"
fi
echo ""

# Step 5: Verify installation
echo "Step 5: Verifying installation..."
echo ""

# Check Claude Code
if command -v claude &> /dev/null; then
    CLAUDE_VERSION=$(claude --version 2>/dev/null | head -n1)
    print_status "Claude Code: $CLAUDE_VERSION"
else
    print_warning "Claude Code not found. Install from: https://claude.ai/download"
fi

# Check WeasyPrint
python3 -c "from weasyprint import HTML; print('WeasyPrint loaded successfully')" 2>/dev/null && \
    print_status "WeasyPrint: Ready for PDF generation" || \
    print_warning "WeasyPrint: May need DYLD_LIBRARY_PATH set on macOS"

# Check SerpAPI configuration
if grep -q "SERPAPI_KEY=." .env 2>/dev/null; then
    print_status "SerpAPI: Configured"
else
    print_warning "SerpAPI: Not configured (optional - for automated job search)"
fi
echo ""

# Done
echo "================================================"
echo -e "${GREEN}Setup complete!${NC}"
echo "================================================"
echo ""
echo "Next steps:"
echo "  1. Edit your CV:           nano cv/base_cv.md"
echo "  2. Edit your profile:      nano config/candidate_profile.yaml"
echo "  3. (Optional) Add SerpAPI: nano .env"
echo ""
echo "To start the application:"
if [[ "$OS" == "Darwin" ]]; then
    echo "  source venv/bin/activate"
    echo "  DYLD_LIBRARY_PATH=\"/opt/homebrew/lib\" python3 -m uvicorn src.main:app --port 8080"
else
    echo "  source venv/bin/activate"
    echo "  python3 -m uvicorn src.main:app --port 8080"
fi
echo ""
echo "Then open: http://localhost:8080"
echo ""

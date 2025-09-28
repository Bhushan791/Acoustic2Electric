#!/usr/bin/env python3
"""
🎸 Guitar Tone Transformer Server
Advanced Acoustic-to-Electric Guitar Converter

Run this script to start the Flask development server.
"""

import os
import sys

def check_dependencies():
    """Check if all required dependencies are installed"""
    required_modules = [
        'flask', 'numpy', 'scipy', 'librosa', 
        'soundfile', 'werkzeug'
    ]
    
    missing_modules = []
    for module in required_modules:
        try:
            __import__(module)
        except ImportError:
            missing_modules.append(module)
    
    if missing_modules:
        print("❌ Missing required modules:")
        for module in missing_modules:
            print(f"   - {module}")
        print("\n💡 Install missing modules with:")
        print("   pip install -r requirements.txt")
        return False
    
    return True

def main():
    """Main function to run the server"""
    print("🎸 Guitar Tone Transformer")
    print("=" * 50)
    
    # Check dependencies
    if not check_dependencies():
        sys.exit(1)
    
    print("✅ All dependencies found")
    print("🚀 Starting Flask server...")
    print("🌐 Server will be available at: http://localhost:5000")
    print("🔧 Debug mode: ON")
    print("=" * 50)
    
    # Import and run the Flask app
    from app import app
    
    try:
        app.run(
            debug=True,
            host='0.0.0.0',
            port=5000,
            use_reloader=True,
            threaded=True
        )
    except KeyboardInterrupt:
        print("\n👋 Server stopped by user")
    except Exception as e:
        print(f"❌ Server error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()

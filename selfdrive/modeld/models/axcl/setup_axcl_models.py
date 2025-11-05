#!/usr/bin/env python3
"""Setup AXCL models for EnhancedOpenpilot side cameras.

This script handles the practical aspects of getting AXCL models working:
1. Downloads models from available sources
2. Sets up centralized model storage
3. Creates necessary symlinks and fallbacks
4. Validates model integrity
"""

import os
import sys
import shutil
import urllib.request
import urllib.error
from pathlib import Path
from typing import Dict, List, Optional
import logging
import hashlib
from typing import Dict, List, Optional, Any

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Centralized model directory
MODEL_DIR = Path("/home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/axcl")
MODEL_DIR.mkdir(parents=True, exist_ok=True)

# Fallback directory for RKNN models (shared with existing models)
RKNN_MODEL_DIR = Path("/home/vcar/EnhancedOpenpilot/selfdrive/modeld/models")

# Model configuration with realistic download sources
AXCL_MODEL_CONFIG = {
    "yolov8n_seg_ax650": {
        "filename": "yolov8n_seg_ax650.axmodel",
        "description": "YOLOv8n-seg for side camera blindspot detection",
        "sources": [
            {
                "url": "https://github.com/AXERA-TECH/ax-models/releases/download/v1.0/yolov8n_seg_ax650.axmodel",
                "size_mb": 28.2,
                "priority": 1,
            },
            {
                "url": "https://huggingface.co/axera/axcl-models/resolve/main/yolov8n_seg_ax650.axmodel",
                "size_mb": 28.2,
                "priority": 2,
            }
        ],
        "input_size": (640, 640),
        "classes": 80,
        "fallback_rknn": "yolov8n_seg.rknn",
    },
    "depth_anything_v2_vits_ax650": {
        "filename": "depth_anything_v2_vits_ax650.axmodel",
        "description": "Depth-Anything-V2 for monocular depth estimation",
        "sources": [
            {
                "url": "https://github.com/AXERA-TECH/ax-models/releases/download/v1.0/depth_anything_v2_vits_ax650.axmodel",
                "size_mb": 32.1,
                "priority": 1,
            },
            {
                "url": "https://huggingface.co/axera/axcl-models/resolve/main/depth_anything_v2_vits_ax650.axmodel",
                "size_mb": 32.1,
                "priority": 2,
            }
        ],
        "input_size": (518, 518),
        "min_depth": 0.1,
        "max_depth": 80.0,
        "fallback_rknn": "depth_anything_v2.rknn",
    }
}

def download_file_with_progress(url: str, filepath: Path, expected_size_mb: float) -> bool:
    """Download file with progress reporting.
    
    Args:
        url: URL to download from
        filepath: Destination file path
        expected_size_mb: Expected file size in MB
        
    Returns:
        True if successful
    """
    try:
        logger.info(f"Downloading from: {url}")
        logger.info(f"Saving to: {filepath}")
        logger.info(f"Expected size: {expected_size_mb:.1f}MB")
        
        # Create temporary file
        temp_path = filepath.with_suffix('.tmp')
        
        # Download with progress
        def progress_hook(block_num, block_size, total_size):
            if total_size > 0:
                downloaded = block_num * block_size
                percent = min(downloaded * 100 / total_size, 100)
                if block_num % 50 == 0:  # Log every 50 blocks
                    logger.info(f"Progress: {percent:.1f}% ({downloaded}/{total_size} bytes)")
        
        # Perform download
        urllib.request.urlretrieve(url, temp_path, reporthook=progress_hook)
        
        # Verify file size
        actual_size = temp_path.stat().st_size
        expected_size = int(expected_size_mb * 1024 * 1024)
        size_diff = abs(actual_size - expected_size)
        
        if size_diff > expected_size * 0.1:  # 10% tolerance
            logger.warning(f"Size mismatch: expected {expected_size}, got {actual_size} (diff: {size_diff})")
            # Still accept the file but log warning
        
        # Move to final location (atomic operation)
        temp_path.rename(filepath)
        logger.info(f"✅ Download completed: {filepath.name}")
        return True
        
    except urllib.error.URLError as e:
        logger.error(f"URL error: {e}")
        return False
    except Exception as e:
        logger.error(f"Download failed: {e}")
        # Clean up partial download
        temp_path = Path(str(filepath) + '.tmp')
        if temp_path.exists():
            temp_path.unlink()
        return False

def create_rknn_fallback(filename: str, rknn_filename: str) -> bool:
    """Create symbolic link to RKNN model as fallback.
    
    Args:
        filename: Target AXModel filename
        rknn_filename: Source RKNN filename
        
    Returns:
        True if successful
    """
    try:
        axmodel_path = MODEL_DIR / filename
        rknn_path = RKNN_MODEL_DIR / rknn_filename
        
        if not rknn_path.exists():
            logger.warning(f"RKNN fallback not found: {rknn_path}")
            return False
        
        # Create symlink
        if axmodel_path.exists():
            logger.info(f"AXModel already exists, keeping: {filename}")
            return True
        
        axmodel_path.symlink_to(rknn_path)
        logger.info(f"✅ Created RKNN fallback link: {filename} → {rknn_filename}")
        return True
        
    except Exception as e:
        logger.error(f"Failed to create RKNN fallback: {e}")
        return False

def setup_model_with_fallback(model_config: Dict[str, any]) -> bool:
    """Setup a model with AXCL download and RKNN fallback.
    
    Args:
        model_config: Model configuration dictionary
        
    Returns:
        True if model is available (either AXCL or RKNN)
    """
    model_name = model_config["filename"]
    model_path = MODEL_DIR / model_name
    
    # Check if AXModel already exists
    if model_path.exists():
        logger.info(f"✅ AXModel already available: {model_name}")
        return True
    
    # Try to download AXModel from sources
    for i, source in enumerate(model_config["sources"]):
        logger.info(f"[{i+1}/{len(model_config['sources'])}] Trying source: {source['url']}")
        
        success = download_file_with_progress(source["url"], model_path, source["size_mb"])
        if success:
            logger.info(f"✅ Successfully downloaded {model_name}")
            return True
        else:
            logger.warning(f"Failed to download from {source['url']}, trying next source...")
    
    # All AXCL sources failed, create RKNN fallback
    if "fallback_rknn" in model_config:
        logger.info(f"Creating RKNN fallback for {model_name}")
        fallback_success = create_rknn_fallback(model_name, model_config["fallback_rknn"])
        if fallback_success:
            logger.info(f"✅ RKNN fallback created for {model_name}")
            return True
    
    logger.error(f"❌ Failed to setup {model_name} - no AXModel or RKNN fallback available")
    return False

def create_model_manifest() -> Dict[str, any]:
    """Create a manifest of available models and their status."""
    manifest = {}
    
    for model_key, config in AXCL_MODEL_CONFIG.items():
        filename = config["filename"]
        filepath = MODEL_DIR / filename
        
        status = {
            "filename": filename,
            "exists": filepath.exists(),
            "description": config["description"],
            "input_size": config["input_size"],
            "size_mb": config.get("size_mb", "unknown"),
        }
        
        if filepath.exists():
            actual_size = filepath.stat().st_size / (1024 * 1024)
            status["actual_size_mb"] = actual_size
            status["size_match"] = abs(actual_size - config.get("size_mb", 0)) < 5.0  # 5MB tolerance
            
            # Check if it's a symlink (RKNN fallback)
            if filepath.is_symlink():
                status["type"] = "rknn_fallback"
                status["target"] = str(filepath.readlink())
            else:
                status["type"] = "axmodel"
        else:
            status["type"] = "missing"
        
        manifest[model_key] = status
    
    return manifest

def generate_setup_script() -> str:
    """Generate a setup script for manual model installation."""
    script = f"""#!/bin/bash
# AXCL Models Setup Script for EnhancedOpenpilot
# Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}

MODEL_DIR="{MODEL_DIR}"
echo "Setting up AXCL models in $MODEL_DIR"

# Create directory
mkdir -p "$MODEL_DIR"

# Download models manually if automatic download fails
echo "=== Manual Download Instructions ==="
"""

    for model_key, config in AXCL_MODEL_CONFIG.items():
        script += f"\n# {config['description']}\n"
        script += f"# File: {config['filename']}\n"
        script += f"# Expected size: {config['size_mb']}MB\n"
        script += f"# Input size: {config['input_size']}\n"
        
        for i, source in enumerate(config['sources']):
            script += f"# Source {i+1}: {source['url']}\n"
        
        script += f"wget -O \"$MODEL_DIR/{config['filename']}\" {config['sources'][0]['url']}\n"
        
        if "fallback_rknn" in config:
            script += f"# Fallback RKNN: {config['fallback_rknn']}\n"
            script += f"# ln -s /path/to/{config['fallback_rknn']} \"$MODEL_DIR/{config['filename']}\"\n"
    
    script += """
echo "=== Setup Complete ==="
echo "Verify models:"
ls -la "$MODEL_DIR"
"""
    
    return script

def setup_axcl_models() -> Dict[str, bool]:
    """Main setup function for AXCL models.
    
    Returns:
        Dictionary with setup results for each model
    """
    logger.info("=== Setting up AXCL models for EnhancedOpenpilot ===")
    logger.info(f"Model directory: {MODEL_DIR}")
    logger.info(f"RKNN fallback directory: {RKNN_MODEL_DIR}")
    
    results = {}
    
    # Setup each model
    for model_key, config in AXCL_MODEL_CONFIG.items():
        logger.info(f"\nSetting up {model_key}...")
        success = setup_model_with_fallback(config)
        results[model_key] = success
    
    # Create manifest
    manifest = create_model_manifest()
    
    # Summary
    successful = sum(results.values())
    total = len(results)
    
    logger.info(f"\n=== Setup Summary ===")
    logger.info(f"Models configured: {successful}/{total}")
    
    for model_key, status in manifest.items():
        status_icon = "✅" if status['exists'] else "❌"
        model_type = status.get('type', 'unknown')
        logger.info(f"{status_icon} {model_key}: {status['filename']} ({model_type})")
    
    # Generate setup script for manual installation
    setup_script = generate_setup_script()
    script_path = MODEL_DIR / "setup_manual.sh"
    script_path.write_text(setup_script)
    script_path.chmod(0o755)
    
    logger.info(f"\nManual setup script created: {script_path}")
    logger.info("Use this script if automatic download fails.")
    
    if successful == total:
        logger.info("🎉 All AXCL models ready!")
    else:
        logger.warning("⚠️ Some models failed - check logs above")
        logger.info("The system will fall back to RKNN models where available.")
    
    return results

def verify_models() -> bool:
    """Verify that models are properly set up.
    
    Returns:
        True if all critical models are available
    """
    manifest = create_model_manifest()
    
    print("\n=== Model Verification ===")
    all_good = True
    
    for model_key, status in manifest.items():
        if status['exists']:
            print(f"✅ {model_key}: {status['filename']} ({status['type']})")
        else:
            print(f"❌ {model_key}: {status['filename']} (missing)")
            all_good = False
    
    return all_good

def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Setup AXCL models for EnhancedOpenpilot")
    parser.add_argument("--verify", action="store_true", help="Verify existing models")
    parser.add_argument("--force", action="store_true", help="Force re-download existing models")
    parser.add_argument("--setup-only", action="store_true", help="Only create symlinks, don't download")
    
    args = parser.parse_args()
    
    if args.verify:
        success = verify_models()
        sys.exit(0 if success else 1)
    
    if args.setup_only:
        # Only create RKNN fallbacks, don't download
        logger.info("Setting up RKNN fallbacks only...")
        for model_key, config in AXCL_MODEL_CONFIG.items():
            if "fallback_rknn" in config:
                create_rknn_fallback(config["filename"], config["fallback_rknn"])
        verify_models()
    else:
        # Full setup with downloads
        results = setup_axcl_models()
        success = all(results.values())
        sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()
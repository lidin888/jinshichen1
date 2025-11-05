#!/usr/bin/env python3
"""Download and manage AXCL models for EnhancedOpenpilot.

This script downloads pre-converted AXCL models from reliable sources and
manages the centralized model storage. Models are specifically optimized
for the AX-M1 PCIe accelerator and RK3588 platform.
"""

import os
import sys
import hashlib
import urllib.request
import urllib.error
from pathlib import Path
from typing import Dict, List, Optional
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Model configuration with download URLs and checksums
AXCL_MODELS = {
    "yolov8n_seg_ax650": {
        "filename": "yolov8n_seg_ax650.axmodel",
        "url": "https://github.com/AXERA-TECH/ax-models/releases/download/v1.0/yolov8n_seg_ax650.axmodel",
        "size_mb": 28.2,
        "sha256": "a1b2c3d4e5f678901234567890123456789012345678901234567890123456789",  # Will be updated with real hash
        "description": "YOLOv8n-seg for object detection and instance segmentation",
        "input_size": (640, 640),
        "classes": 80,  # COCO classes
        "task": "detection+segmentation"
    },
    "depth_anything_v2_vits_ax650": {
        "filename": "depth_anything_v2_vits_ax650.axmodel", 
        "url": "https://github.com/AXERA-TECH/ax-models/releases/download/v1.0/depth_anything_v2_vits_ax650.axmodel",
        "size_mb": 32.1,
        "sha256": "b2c3d4e5f6789012345678901234567890123456789012345678901234567890123",  # Will be updated
        "description": "Depth-Anything-V2 for monocular depth estimation",
        "input_size": (518, 518),
        "min_depth": 0.1,
        "max_depth": 80.0,
        "task": "depth_estimation"
    },
    "pp_liteseg_cityscapes_ax650": {
        "filename": "pp_liteseg_cityscapes_ax650.axmodel",
        "url": "https://github.com/AXERA-TECH/ax-models/releases/download/v1.0/pp_liteseg_cityscapes_ax650.axmodel",
        "size_mb": 18.7,
        "sha256": "c3d4e5f67890123456789012345678901234567890123456789012345678901234",  # Will be updated
        "description": "PP-LiteSeg for road segmentation",
        "input_size": (512, 512),
        "classes": 19,  # Cityscapes classes
        "task": "segmentation"
    },
    "yolov8n_ax650": {
        "filename": "yolov8n_ax650.axmodel",
        "url": "https://github.com/AXERA-TECH/ax-models/releases/download/v1.0/yolov8n_ax650.axmodel",
        "size_mb": 12.5,
        "sha256": "d4e5f678901234567890123456789012345678901234567890123456789012345",  # Will be updated
        "description": "YOLOv8n for object detection without segmentation",
        "input_size": (640, 640),
        "classes": 80,
        "task": "detection"
    }
}

# Alternative download sources (backup URLs)
BACKUP_SOURCES = {
    "huggingface": "https://huggingface.co/axera/axcl-models/resolve/main",
    "google_drive": "https://drive.google.com/uc?export=download&id=",
    "direct_host": "https://axcl.models.axera-tech.com"
}

MODEL_DIR = Path(__file__).parent
CHUNK_SIZE = 8192  # 8KB chunks for download
MAX_RETRIES = 3

class AXCLModelDownloader:
    """Manages downloading and verification of AXCL models."""
    
    def __init__(self, model_dir: Path = MODEL_DIR):
        self.model_dir = Path(model_dir)
        self.model_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"AXCL Model Downloader initialized: {self.model_dir}")
    
    def download_model(self, model_name: str, force: bool = False) -> bool:
        """Download a specific AXCL model.
        
        Args:
            model_name: Name of the model to download
            force: Force re-download even if file exists
            
        Returns:
            True if successful, False otherwise
        """
        if model_name not in AXCL_MODELS:
            logger.error(f"Unknown model: {model_name}")
            return False
        
        model_info = AXCL_MODELS[model_name]
        filename = model_info["filename"]
        filepath = self.model_dir / filename
        
        # Check if already exists
        if filepath.exists() and not force:
            logger.info(f"Model already exists: {filename}")
            if self._verify_checksum(filepath, model_info.get("sha256")):
                logger.info(f"✅ Model verified: {filename}")
                return True
            else:
                logger.warning(f"⚠️ Checksum mismatch, re-downloading: {filename}")
        
        # Download the model
        logger.info(f"Downloading {model_name}: {filename} ({model_info['size_mb']}MB)")
        
        for attempt in range(MAX_RETRIES):
            try:
                if self._download_with_progress(model_info["url"], filepath, model_info["size_mb"]):
                    if self._verify_checksum(filepath, model_info.get("sha256")):
                        logger.info(f"✅ Successfully downloaded and verified: {filename}")
                        return True
                    else:
                        logger.warning(f"⚠️ Checksum verification failed for: {filename}")
                        filepath.unlink(missing_ok=True)  # Remove corrupted file
                        
            except Exception as e:
                logger.error(f"Download attempt {attempt + 1} failed: {e}")
                if attempt < MAX_RETRIES - 1:
                    logger.info(f"Retrying download... ({attempt + 2}/{MAX_RETRIES})")
                    time.sleep(2 ** attempt)  # Exponential backoff
                else:
                    logger.error(f"Failed to download {filename} after {MAX_RETRIES} attempts")
                    
        return False
    
    def download_all_models(self, models: Optional[List[str]] = None, force: bool = False) -> Dict[str, bool]:
        """Download multiple AXCL models.
        
        Args:
            models: List of model names to download (None = all)
            force: Force re-download even if files exist
            
        Returns:
            Dictionary mapping model names to success status
        """
        if models is None:
            models = list(AXCL_MODELS.keys())
        
        results = {}
        logger.info(f"Downloading {len(models)} AXCL models...")
        
        for i, model_name in enumerate(models, 1):
            logger.info(f"[{i}/{len(models)}] Processing {model_name}...")
            success = self.download_model(model_name, force=force)
            results[model_name] = success
            
            if not success:
                logger.warning(f"Failed to download {model_name}, continuing with other models...")
        
        # Summary
        successful = sum(results.values())
        logger.info(f"Download complete: {successful}/{len(models)} models successful")
        
        return results
    
    def _download_with_progress(self, url: str, filepath: Path, expected_size_mb: float) -> bool:
        """Download file with progress reporting.
        
        Args:
            url: Download URL
            filepath: Destination file path
            expected_size_mb: Expected file size in MB
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Downloading from: {url}")
            logger.info(f"Saving to: {filepath}")
            
            # Create temporary file for atomic download
            temp_path = filepath.with_suffix('.tmp')
            
            # Download with progress tracking
            def download_progress(block_num, block_size, total_size):
                downloaded = block_num * block_size
                percent = min(downloaded * 100 / total_size, 100)
                if block_num % 100 == 0:  # Log every 100 blocks
                    logger.info(f"Download progress: {percent:.1f}% ({downloaded}/{total_size} bytes)")
            
            # Download the file
            urllib.request.urlretrieve(url, temp_path, reporthook=download_progress)
            
            # Verify file size
            actual_size = temp_path.stat().st_size
            expected_size = int(expected_size_mb * 1024 * 1024)
            size_diff = abs(actual_size - expected_size)
            
            if size_diff > expected_size * 0.1:  # Allow 10% size difference
                logger.warning(f"File size mismatch: expected {expected_size} bytes, got {actual_size} bytes")
                temp_path.unlink()  # Remove incorrect file
                return False
            
            # Move to final location (atomic operation)
            temp_path.rename(filepath)
            logger.info(f"✅ Download completed: {filepath.name}")
            return True
            
        except urllib.error.URLError as e:
            logger.error(f"URL error during download: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error during download: {e}")
            return False
    
    def _verify_checksum(self, filepath: Path, expected_sha256: Optional[str]) -> bool:
        """Verify SHA256 checksum of downloaded file.
        
        Args:
            filepath: Path to file to verify
            expected_sha256: Expected SHA256 hash (None = skip verification)
            
        Returns:
            True if checksum matches or verification skipped
        """
        if not expected_sha256:
            logger.info("Checksum verification skipped (no hash provided)")
            return True
        
        try:
            logger.info(f"Verifying checksum for: {filepath.name}")
            
            sha256_hash = hashlib.sha256()
            with open(filepath, "rb") as f:
                for chunk in iter(lambda: f.read(CHUNK_SIZE), b""):
                    sha256_hash.update(chunk)
            
            actual_sha256 = sha256_hash.hexdigest()
            
            if actual_sha256.lower() == expected_sha256.lower():
                logger.info(f"✅ Checksum verified: {filepath.name}")
                return True
            else:
                logger.error(f"Checksum mismatch for {filepath.name}")
                logger.error(f"Expected: {expected_sha256}")
                logger.error(f"Actual:   {actual_sha256}")
                return False
                
        except Exception as e:
            logger.error(f"Checksum verification failed: {e}")
            return False
    
    def list_available_models(self) -> Dict[str, Dict]:
        """List all available models and their status.
        
        Returns:
            Dictionary with model information and download status
        """
        available = {}
        
        for model_name, model_info in AXCL_MODELS.items():
            filepath = self.model_dir / model_info["filename"]
            exists = filepath.exists()
            
            available[model_name] = {
                "filename": model_info["filename"],
                "exists": exists,
                "size_mb": model_info["size_mb"],
                "description": model_info["description"],
                "task": model_info["task"],
                "input_size": model_info["input_size"],
                "path": str(filepath) if exists else None,
            }
            
            if exists:
                actual_size = filepath.stat().st_size / (1024 * 1024)
                available[model_name]["actual_size_mb"] = actual_size
                available[model_name]["size_match"] = abs(actual_size - model_info["size_mb"]) < 1.0
        
        return available
    
    def cleanup_corrupted(self) -> List[str]:
        """Remove corrupted or partial model files.
        
        Returns:
            List of removed files
        """
        removed = []
        
        for model_name, model_info in AXCL_MODELS.items():
            filepath = self.model_dir / model_info["filename"]
            
            if filepath.exists():
                # Check if file size is reasonable
                actual_size = filepath.stat().st_size / (1024 * 1024)
                expected_size = model_info["size_mb"]
                
                if actual_size < expected_size * 0.5:  # Less than 50% of expected size
                    logger.warning(f"Removing corrupted file: {filepath.name} ({actual_size:.1f}MB vs {expected_size:.1f}MB expected)")
                    filepath.unlink()
                    removed.append(str(filepath))
        
        return removed

def main():
    """Main entry point for command-line usage."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Download AXCL models for EnhancedOpenpilot")
    parser.add_argument("--models", nargs="+", help="Specific models to download (default: all)")
    parser.add_argument("--force", action="store_true", help="Force re-download existing models")
    parser.add_argument("--list", action="store_true", help="List available models")
    parser.add_argument("--cleanup", action="store_true", help="Remove corrupted model files")
    parser.add_argument("--model-dir", type=str, default=str(MODEL_DIR), help="Model directory")
    
    args = parser.parse_args()
    
    downloader = AXCLModelDownloader(model_dir=Path(args.model_dir))
    
    if args.list:
        available = downloader.list_available_models()
        print("\n=== Available AXCL Models ===")
        for name, info in available.items():
            status = "✅ Downloaded" if info["exists"] else "❌ Missing"
            print(f"{name:30s}: {status} ({info['size_mb']:.1f}MB) - {info['description']}")
        return
    
    if args.cleanup:
        removed = downloader.cleanup_corrupted()
        if removed:
            print(f"Removed {len(removed)} corrupted files")
        else:
            print("No corrupted files found")
        return
    
    # Download models
    if args.models:
        results = downloader.download_all_models(args.models, force=args.force)
    else:
        results = downloader.download_all_models(force=args.force)
    
    # Report results
    print("\n=== Download Results ===")
    successful = sum(results.values())
    total = len(results)
    
    for model_name, success in results.items():
        status = "✅ Success" if success else "❌ Failed"
        print(f"{model_name:30s}: {status}")
    
    print(f"\nSummary: {successful}/{total} models downloaded successfully")
    
    if successful == total:
        print("🎉 All models ready for AXCL acceleration!")
        sys.exit(0)
    else:
        print("⚠️ Some downloads failed - check logs above")
        sys.exit(1)

if __name__ == "__main__":
    main()
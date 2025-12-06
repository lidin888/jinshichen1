#!/usr/bin/env python3
"""
Deployment script for camera daemon migration to unified Camera HAL.
Handles deployment, rollback, and verification of migrated camera daemons.
"""

import os
import sys
import shutil
import logging
import argparse
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] Deploy: %(message)s'
)
logger = logging.getLogger(__name__)

# Deployment configuration
DEPLOYMENT_CONFIG = {
    'backup_suffix': '.backup.pre_migration',
    'migration_files': {
        'camerad': {
            'original': 'selfdrive/camerad/camerad.py',
            'migrated': 'selfdrive/camerad/camerad_migrated.py',
            'target': 'selfdrive/camerad/camerad.py'
        },
        'webcamd': {
            'original': 'selfdrive/webcamd/webcamd.py',
            'migrated': 'selfdrive/webcamd/webcamd_migrated.py',
            'target': 'selfdrive/webcamd/webcamd.py'
        },
        'leftd': {
            'original': 'selfdrive/leftd/leftd.py',
            'migrated': 'selfdrive/sidecam/leftd_migrated.py',
            'target': 'selfdrive/leftd/leftd.py'
        },
        'rightd': {
            'original': 'selfdrive/rightd/rightd.py',
            'migrated': 'selfdrive/sidecam/rightd_migrated.py',
            'target': 'selfdrive/rightd/rightd.py'
        }
    },
    'support_files': {
        'sidecam_core': 'selfdrive/sidecam/sidecam_migrated.py',
        'migration_summary': 'selfdrive/camera/test/PHASE4_TESTING_REPORT.md'
    },
    'launch_scripts': {
        'launch_openpilot': 'launch_openpilot.sh',
        'launch_env': 'launch_env.sh'
    }
}


class CameraMigrationDeployer:
    """Handles deployment and rollback of camera daemon migration."""
    
    def __init__(self, project_root: Path, dry_run: bool = False):
        self.project_root = project_root
        self.dry_run = dry_run
        self.deployment_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.backup_dir = project_root / "backups" / f"camera_migration_{self.deployment_id}"
        
    def validate_environment(self) -> bool:
        """Validate deployment environment."""
        logger.info("🔍 Validating deployment environment...")
        
        required_paths = [
            self.project_root / "selfdrive" / "camerad",
            self.project_root / "selfdrive" / "webcamd",
            self.project_root / "selfdrive" / "leftd",
            self.project_root / "selfdrive" / "rightd",
            self.project_root / "selfdrive" / "sidecam",
            self.project_root / "selfdrive" / "camera" / "test"
        ]
        
        for path in required_paths:
            if not path.exists():
                logger.error(f"❌ Required path does not exist: {path}")
                return False
        
        # Check for migrated files
        for daemon, files in DEPLOYMENT_CONFIG['migration_files'].items():
            migrated_path = self.project_root / files['migrated']
            if not migrated_path.exists():
                logger.error(f"❌ Migrated file not found: {migrated_path}")
                return False
        
        logger.info("✅ Environment validation passed")
        return True
    
    def create_backup(self) -> bool:
        """Create backup of original files."""
        logger.info(f"📦 Creating backup in: {self.backup_dir}")
        
        if self.dry_run:
            logger.info("🚧 Dry run - would create backup directory")
            return True
        
        try:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            
            # Backup original daemon files
            for daemon, files in DEPLOYMENT_CONFIG['migration_files'].items():
                original_path = self.project_root / files['original']
                if original_path.exists():
                    backup_path = self.backup_dir / f"{daemon}.py"
                    shutil.copy2(original_path, backup_path)
                    logger.info(f"✅ Backed up {daemon} to {backup_path}")
                else:
                    logger.warning(f"⚠️  Original {daemon} not found, skipping backup")
            
            # Backup launch scripts
            for script_name, script_path in DEPLOYMENT_CONFIG['launch_scripts'].items():
                script_full_path = self.project_root / script_path
                if script_full_path.exists():
                    backup_path = self.backup_dir / script_path
                    backup_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(script_full_path, backup_path)
                    logger.info(f"✅ Backed up {script_path} to {backup_path}")
            
            # Create deployment manifest
            manifest = {
                'deployment_id': self.deployment_id,
                'timestamp': datetime.now().isoformat(),
                'backed_up_files': list(DEPLOYMENT_CONFIG['migration_files'].keys()),
                'backup_location': str(self.backup_dir)
            }
            
            manifest_path = self.backup_dir / "deployment_manifest.json"
            with open(manifest_path, 'w') as f:
                import json
                json.dump(manifest, f, indent=2)
            
            logger.info("✅ Backup creation completed")
            return True
            
        except Exception as e:
            logger.error(f"❌ Backup creation failed: {e}")
            return False
    
    def deploy_migration(self) -> bool:
        """Deploy the migrated camera daemons."""
        logger.info("🚀 Deploying camera daemon migration...")
        
        try:
            # Deploy migrated daemon files
            for daemon, files in DEPLOYMENT_CONFIG['migration_files'].items():
                original_path = self.project_root / files['original']
                migrated_path = self.project_root / files['migrated']
                target_path = self.project_root / files['target']
                
                if self.dry_run:
                    logger.info(f"🚧 Dry run - would deploy {daemon}:")
                    logger.info(f"   Source: {migrated_path}")
                    logger.info(f"   Target: {target_path}")
                    continue
                
                if not migrated_path.exists():
                    logger.error(f"❌ Migrated file not found: {migrated_path}")
                    return False
                
                # Copy migrated file to target location
                shutil.copy2(migrated_path, target_path)
                logger.info(f"✅ Deployed {daemon} migration")
            
            # Update launch scripts if needed
            self._update_launch_scripts()
            
            logger.info("✅ Migration deployment completed")
            return True
            
        except Exception as e:
            logger.error(f"❌ Migration deployment failed: {e}")
            return False
    
    def _update_launch_scripts(self):
        """Update launch scripts for unified camera HAL."""
        logger.info("📝 Updating launch scripts for unified HAL...")
        
        # Update launch_env.sh to include camera HAL configuration
        launch_env_path = self.project_root / "launch_env.sh"
        
        if launch_env_path.exists():
            hal_config = """
# Unified Camera HAL Configuration
export CAMERA_HAL_ENABLED="1"
export CAMERA_HAL_VERSION="unified_v1.0"
export CAMERA_HAL_LOG_LEVEL="INFO"

# Camera-specific configurations
export CAMERAD_HAL_BACKEND="ar0231"
export WEBCAMD_HAL_BACKEND="uvc"  
export LEFTDD_HAL_BACKEND="uvc"
export RIGHTD_HAL_BACKEND="uvc"

# AXCL Integration
export AXCL_ENABLED="1"
export AXCL_PCIE_DEVICE="auto"
export AXCL_LOG_LEVEL="INFO"
"""
            
            if self.dry_run:
                logger.info("🚧 Dry run - would update launch_env.sh with HAL configuration")
                return
            
            with open(launch_env_path, 'a') as f:
                f.write(hal_config)
            
            logger.info("✅ Updated launch_env.sh with HAL configuration")
    
    def verify_deployment(self) -> bool:
        """Verify successful deployment."""
        logger.info("🔍 Verifying deployment...")
        
        verification_results = {}
        
        # Check that migrated files are in place
        for daemon, files in DEPLOYMENT_CONFIG['migration_files'].items():
            target_path = self.project_root / files['target']
            
            if target_path.exists():
                # Basic validation - check file size and content
                file_size = target_path.stat().st_size
                if file_size > 1000:  # Should be substantial
                    with open(target_path, 'r') as f:
                        content = f.read()
                        if 'unified Camera HAL' in content or 'Camera HAL' in content:
                            verification_results[daemon] = True
                            logger.info(f"✅ {daemon} deployment verified")
                        else:
                            verification_results[daemon] = False
                            logger.warning(f"⚠️  {daemon} content verification failed")
                else:
                    verification_results[daemon] = False
                    logger.warning(f"⚠️  {daemon} file size too small")
            else:
                verification_results[daemon] = False
                logger.error(f"❌ {daemon} target file missing")
        
        # Check support files
        for file_name, file_path in DEPLOYMENT_CONFIG['support_files'].items():
            full_path = self.project_root / file_path
            if full_path.exists():
                logger.info(f"✅ Support file {file_name} verified")
            else:
                logger.warning(f"⚠️  Support file {file_name} missing")
        
        success = all(verification_results.values())
        if success:
            logger.info("✅ Deployment verification successful")
        else:
            logger.error("❌ Deployment verification failed")
        
        return success
    
    def rollback_deployment(self) -> bool:
        """Rollback to original camera daemons."""
        logger.info("🔄 Rolling back camera daemon migration...")
        
        try:
            # Find the most recent backup
            backup_parent = self.project_root / "backups"
            if not backup_parent.exists():
                logger.error("❌ No backups found")
                return False
            
            backup_dirs = sorted(backup_parent.glob("camera_migration_*"))
            if not backup_dirs:
                logger.error("❌ No migration backups found")
                return False
            
            latest_backup = backup_dirs[-1]
            logger.info(f"📦 Using backup: {latest_backup}")
            
            # Restore original files
            for daemon, files in DEPLOYMENT_CONFIG['migration_files'].items():
                backup_file = latest_backup / f"{daemon}.py"
                target_path = self.project_root / files['target']
                
                if backup_file.exists():
                    if self.dry_run:
                        logger.info(f"🚧 Dry run - would restore {daemon}")
                        continue
                    
                    shutil.copy2(backup_file, target_path)
                    logger.info(f"✅ Restored {daemon} from backup")
                else:
                    logger.warning(f"⚠️  Backup file not found for {daemon}")
            
            # Restore launch scripts
            for script_name, script_path in DEPLOYMENT_CONFIG['launch_scripts'].items():
                backup_script = latest_backup / script_path
                target_script = self.project_root / script_path
                
                if backup_script.exists():
                    if self.dry_run:
                        logger.info(f"🚧 Dry run - would restore {script_path}")
                        continue
                    
                    shutil.copy2(backup_script, target_script)
                    logger.info(f"✅ Restored {script_path} from backup")
            
            logger.info("✅ Rollback completed successfully")
            return True
            
        except Exception as e:
            logger.error(f"❌ Rollback failed: {e}")
            return False
    
    def generate_deployment_report(self) -> Dict:
        """Generate deployment report."""
        report = {
            'deployment_id': self.deployment_id,
            'timestamp': datetime.now().isoformat(),
            'project_root': str(self.project_root),
            'backup_location': str(self.backup_dir),
            'migration_files': list(DEPLOYMENT_CONFIG['migration_files'].keys()),
            'status': 'completed' if self.verify_deployment() else 'failed',
            'dry_run': self.dry_run
        }
        
        return report


def main():
    """Main deployment entry point."""
    parser = argparse.ArgumentParser(description='Deploy camera daemon migration to unified HAL')
    parser.add_argument('--project-root', type=Path, default=Path.cwd(),
                       help='OpenPilot project root directory')
    parser.add_argument('--dry-run', action='store_true',
                       help='Perform dry run without making changes')
    parser.add_argument('--rollback', action='store_true',
                       help='Rollback to original camera daemons')
    parser.add_argument('--verify-only', action='store_true',
                       help='Only verify current deployment')
    parser.add_argument('--report', action='store_true',
                       help='Generate deployment report')
    
    args = parser.parse_args()
    
    # Create deployer
    deployer = CameraMigrationDeployer(args.project_root, args.dry_run)
    
    try:
        if args.verify_only:
            success = deployer.verify_deployment()
            sys.exit(0 if success else 1)
        
        if args.rollback:
            success = deployer.rollback_deployment()
            sys.exit(0 if success else 1)
        
        if args.report:
            report = deployer.generate_deployment_report()
            print(json.dumps(report, indent=2))
            sys.exit(0)
        
        # Standard deployment flow
        logger.info("🚀 Starting camera daemon migration deployment")
        
        # Validate environment
        if not deployer.validate_environment():
            logger.error("❌ Environment validation failed")
            sys.exit(1)
        
        # Create backup
        if not deployer.create_backup():
            logger.error("❌ Backup creation failed")
            sys.exit(1)
        
        # Deploy migration
        if not deployer.deploy_migration():
            logger.error("❌ Deployment failed")
            sys.exit(1)
        
        # Verify deployment
        if not deployer.verify_deployment():
            logger.error("❌ Deployment verification failed")
            logger.info("🔄 Attempting automatic rollback...")
            deployer.rollback_deployment()
            sys.exit(1)
        
        # Generate final report
        report = deployer.generate_deployment_report()
        logger.info("🎉 Camera daemon migration deployment completed successfully!")
        logger.info(f"📊 Deployment ID: {report['deployment_id']}")
        logger.info(f"📦 Backup location: {report['backup_location']}")
        
        sys.exit(0)
        
    except KeyboardInterrupt:
        logger.info("\n⚠️  Deployment interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"❌ Unexpected error during deployment: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
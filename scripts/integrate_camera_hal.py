#!/usr/bin/env python3
"""
Integration script for unified Camera HAL with openpilot build system.
Updates SCons build files and integrates with existing build process.
"""

import os
import sys
import logging
import shutil
from pathlib import Path
from typing import Dict, List, Optional

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] Integration: %(message)s'
)
logger = logging.getLogger(__name__)

# Integration configuration
INTEGRATION_CONFIG = {
    'sconstruct_additions': """
# Unified Camera HAL Integration
# Add camera HAL paths to build environment
env.Append(CPPPATH=[
    "#common/hardware/rk3588/camera",
    "#common/hardware/rk3588/camera/include",
])

# Add camera HAL sources
if GetOption('camera_hal'):
    camera_hal_sources = Glob('common/hardware/rk3588/camera/*.cpp') + \
                        Glob('common/hardware/rk3588/camera/*.c')
    env.Append(SOURCES=camera_hal_sources)
    
    # Add camera HAL libraries
    env.Append(LIBS=['camera_hal', 'v4l2', 'pthread'])
""",
    
    'daemon_build_rules': {
        'camerad': {
            'sources': ['selfdrive/camerad/camerad_migrated.py'],
            'dependencies': ['common/hardware/rk3588/camera'],
            'libraries': ['camera_hal', 'ar0231']
        },
        'webcamd': {
            'sources': ['selfdrive/webcamd/webcamd_migrated.py'],
            'dependencies': ['common/hardware/rk3588/camera'],
            'libraries': ['camera_hal', 'uvc']
        },
        'leftd': {
            'sources': ['selfdrive/sidecam/sidecam_migrated.py', 'selfdrive/sidecam/leftd_migrated.py'],
            'dependencies': ['common/hardware/rk3588/camera'],
            'libraries': ['camera_hal', 'uvc']
        },
        'rightd': {
            'sources': ['selfdrive/sidecam/sidecam_migrated.py', 'selfdrive/sidecam/rightd_migrated.py'],
            'dependencies': ['common/hardware/rk3588/camera'],
            'libraries': ['camera_hal', 'uvc']
        }
    }
}


class CameraHALIntegrator:
    """Handles integration of unified Camera HAL with openpilot build system."""
    
    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.sconstruct_path = project_root / "SConstruct"
        self.backup_suffix = ".backup.pre_hal_integration"
        
    def backup_sconstruct(self) -> bool:
        """Backup original SConstruct file."""
        logger.info("📦 Backing up SConstruct file...")
        
        try:
            backup_path = self.sconstruct_path.with_suffix(self.backup_suffix)
            shutil.copy2(self.sconstruct_path, backup_path)
            logger.info(f"✅ Backed up SConstruct to {backup_path}")
            return True
        except Exception as e:
            logger.error(f"❌ Failed to backup SConstruct: {e}")
            return False
    
    def integrate_camera_hal(self) -> bool:
        """Integrate camera HAL into SConstruct."""
        logger.info("🔧 Integrating unified Camera HAL into build system...")
        
        try:
            # Read current SConstruct
            with open(self.sconstruct_path, 'r') as f:
                sconstruct_content = f.read()
            
            # Check if already integrated
            if 'Unified Camera HAL Integration' in sconstruct_content:
                logger.info("✅ Camera HAL already integrated in SConstruct")
                return True
            
            # Find insertion point (before the final sections)
            insertion_points = [
                '# Build system setup',
                '# Include paths',
                '# Library setup',
                'env = Environment('
            ]
            
            insertion_point = None
            for point in insertion_points:
                if point in sconstruct_content:
                    insertion_point = point
                    break
            
            if not insertion_point:
                # Append to end if no good insertion point found
                insertion_point = None
            
            # Insert camera HAL configuration
            if insertion_point:
                # Insert after the found point
                lines = sconstruct_content.split('\n')
                for i, line in enumerate(lines):
                    if insertion_point in line:
                        # Find the next logical section break
                        for j in range(i+1, len(lines)):
                            if lines[j].strip() == '' or lines[j].startswith('#'):
                                lines.insert(j, INTEGRATION_CONFIG['sconstruct_additions'])
                                break
                        break
                new_content = '\n'.join(lines)
            else:
                # Append to end
                new_content = sconstruct_content + '\n' + INTEGRATION_CONFIG['sconstruct_additions']
            
            # Write updated SConstruct
            with open(self.sconstruct_path, 'w') as f:
                f.write(new_content)
            
            logger.info("✅ Integrated camera HAL into SConstruct")
            return True
            
        except Exception as e:
            logger.error(f"❌ Failed to integrate camera HAL: {e}")
            return False
    
    def update_daemon_build_files(self) -> bool:
        """Update build files for migrated camera daemons."""
        logger.info("🔧 Updating daemon build files...")
        
        try:
            # Create SConscript files for each daemon if they don't exist
            for daemon, config in INTEGRATION_CONFIG['daemon_build_rules'].items():
                daemon_dir = self.project_root / "selfdrive" / daemon
                sconscript_path = daemon_dir / "SConscript"
                
                if daemon in ['leftd', 'rightd']:
                    # These use the unified sidecam implementation
                    sconscript_content = f"""
# SConscript for {daemon} with unified Camera HAL
Import('env')

# Add camera HAL dependencies
camera_hal_env = env.Clone()
camera_hal_env.Append(CPPPATH=["#common/hardware/rk3588/camera"])

# Build {daemon} daemon
{daemon}_sources = {config['sources']}
{daemon}_libs = {config['libraries']}

{daemon}_env = camera_hal_env.Clone()
{daemon}_env.Append(LIBS={daemon}_libs)

# Create executable
{daemon} = {daemon}_env.Program('{daemon}', {daemon}_sources)

# Install target
env.Install('#/selfdrive/{daemon}', {daemon})
"""
                else:
                    # Standard daemon build
                    sconscript_content = f"""
# SConscript for {daemon} with unified Camera HAL
Import('env')

# Add camera HAL dependencies
camera_hal_env = env.Clone()
camera_hal_env.Append(CPPPATH=["#common/hardware/rk3588/camera"])

# Build {daemon} daemon
{daemon}_sources = {config['sources']}
{daemon}_libs = {config['libraries']}

{daemon}_env = camera_hal_env.Clone()
{daemon}_env.Append(LIBS={daemon}_libs)

# Create executable
{daemon} = {daemon}_env.Program('{daemon}', {daemon}_sources)

# Install target
env.Install('#/selfdrive/{daemon}', {daemon})
"""
                
                if self.sconscript_path.exists():
                    # Update existing SConscript
                    with open(sconscript_path, 'r') as f:
                        content = f.read()
                    
                    if 'unified Camera HAL' not in content:
                        # Add camera HAL integration
                        content = f"# Unified Camera HAL Integration\n" + content
                        content = content.replace(
                            "Import('env')",
                            "Import('env')\n\n# Add camera HAL dependencies\ncamera_hal_env = env.Clone()\ncamera_hal_env.Append(CPPPATH=[\"#common/hardware/rk3588/camera\"])"
                        )
                        
                        with open(sconscript_path, 'w') as f:
                            f.write(content)
                        
                        logger.info(f"✅ Updated {sconscript_path}")
                else:
                    # Create new SConscript
                    with open(sconscript_path, 'w') as f:
                        f.write(sconscript_content)
                    
                    logger.info(f"✅ Created {sconscript_path}")
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Failed to update daemon build files: {e}")
            return False
    
    def create_build_options(self) -> bool:
        """Create build options for camera HAL."""
        logger.info("🔧 Creating build options for camera HAL...")
        
        try:
            # Add camera HAL build options to SConstruct
            with open(self.sconstruct_path, 'r') as f:
                content = f.read()
            
            build_options_code = """
# Camera HAL build options
AddOption('--camera-hal',
          action='store_true',
          default=True,
          help='Enable unified camera HAL (default: enabled)')

AddOption('--camera-hal-debug',
          action='store_true',
          default=False,
          help='Enable camera HAL debug mode')

AddOption('--axcl-acceleration',
          action='store_true',
          default=True,
          help='Enable AXCL PCIe acceleration (default: enabled)')
"""
            
            # Find location to add build options (near the top)
            if 'AddOption' in content:
                # Add after existing AddOption calls
                lines = content.split('\n')
                for i, line in enumerate(lines):
                    if 'AddOption' in line and i < len(lines) - 1:
                        if not lines[i+1].strip().startswith('AddOption'):
                            lines.insert(i+1, build_options_code.strip())
                            break
                new_content = '\n'.join(lines)
            else:
                # Add near the top after imports
                lines = content.split('\n')
                for i, line in enumerate(lines):
                    if line.strip() == '' and i > 10:  # After some content
                        lines.insert(i, build_options_code.strip())
                        break
                new_content = '\n'.join(lines)
            
            with open(self.sconstruct_path, 'w') as f:
                f.write(new_content)
            
            logger.info("✅ Added camera HAL build options")
            return True
            
        except Exception as e:
            logger.error(f"❌ Failed to create build options: {e}")
            return False
    
    def update_dependencies(self) -> bool:
        """Update build dependencies for camera HAL."""
        logger.info("🔧 Updating build dependencies...")
        
        try:
            # Add camera HAL library dependencies
            with open(self.sconstruct_path, 'r') as f:
                content = f.read()
            
            dependencies_code = """
# Camera HAL dependencies
camera_hal_deps = ['v4l2', 'pthread', 'opencv_core']
if GetOption('axcl_acceleration'):
    camera_hal_deps.extend(['axcl', 'rknn'])

env.Append(LIBS=camera_hal_deps)
"""
            
            # Add after library setup section
            if 'LIBS' in content:
                lines = content.split('\n')
                for i, line in enumerate(lines):
                    if 'LIBS' in line and i < len(lines) - 1:
                        lines.insert(i+1, dependencies_code.strip())
                        break
                new_content = '\n'.join(lines)
            else:
                # Append to end
                new_content = content + '\n' + dependencies_code
            
            with open(self.sconstruct_path, 'w') as f:
                f.write(new_content)
            
            logger.info("✅ Updated build dependencies")
            return True
            
        except Exception as e:
            logger.error(f"❌ Failed to update dependencies: {e}")
            return False
    
    def verify_integration(self) -> bool:
        """Verify successful integration."""
        logger.info("🔍 Verifying build system integration...")
        
        try:
            # Check SConstruct has camera HAL integration
            with open(self.sconstruct_path, 'r') as f:
                content = f.read()
            
            checks = {
                'camera_hal_paths': 'common/hardware/rk3588/camera' in content,
                'build_options': 'AddOption('--camera-hal')' in content,
                'dependencies': 'camera_hal_deps' in content,
                'daemon_integration': 'unified Camera HAL' in content
            }
            
            all_passed = all(checks.values())
            
            for check, passed in checks.items():
                status = "✅" if passed else "❌"
                logger.info(f"{status} {check}: {'PASSED' if passed else 'FAILED'}")
            
            if all_passed:
                logger.info("✅ Build system integration verification successful")
            else:
                logger.error("❌ Build system integration verification failed")
            
            return all_passed
            
        except Exception as e:
            logger.error(f"❌ Verification failed: {e}")
            return False
    
    def create_integration_report(self) -> Dict:
        """Create integration report."""
        report = {
            'project_root': str(self.project_root),
            'sconstruct_modified': self.sconstruct_path.exists(),
            'backup_created': (self.sconstruct_path.with_suffix(self.backup_suffix)).exists(),
            'integration_checks': {
                'sconstruct_backup': (self.sconstruct_path.with_suffix(self.backup_suffix)).exists(),
                'camera_hal_paths': False,
                'build_options': False,
                'daemon_sconscripts': False,
                'dependencies': False
            },
            'recommendations': []
        }
        
        # Run verification to populate checks
        if self.sconstruct_path.exists():
            with open(self.sconstruct_path, 'r') as f:
                content = f.read()
            
            report['integration_checks']['camera_hal_paths'] = 'common/hardware/rk3588/camera' in content
            report['integration_checks']['build_options'] = 'AddOption('--camera-hal')' in content
            report['integration_checks']['dependencies'] = 'camera_hal_deps' in content
            
            # Check for daemon SConscript files
            daemon_sconscripts = []
            for daemon in ['camerad', 'webcamd', 'leftd', 'rightd']:
                sconscript_path = self.project_root / 'selfdrive' / daemon / 'SConscript'
                if sconscript_path.exists():
                    daemon_sconscripts.append(daemon)
            
            report['integration_checks']['daemon_sconscripts'] = len(daemon_sconscripts) > 0
        
        # Generate recommendations
        if not report['integration_checks']['camera_hal_paths']:
            report['recommendations'].append("Add camera HAL include paths to SConstruct")
        
        if not report['integration_checks']['build_options']:
            report['recommendations'].append("Add camera HAL build options to SConstruct")
        
        if not report['integration_checks']['daemon_sconscripts']:
            report['recommendations'].append("Create SConscript files for migrated daemons")
        
        if not report['integration_checks']['dependencies']:
            report['recommendations'].append("Update build dependencies for camera HAL")
        
        return report


def main():
    """Main integration entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Integrate unified Camera HAL with openpilot build system')
    parser.add_argument('--project-root', type=Path, default=Path.cwd(),
                       help='OpenPilot project root directory')
    parser.add_argument('--backup-only', action='store_true',
                       help='Only backup original files')
    parser.add_argument('--verify-only', action='store_true',
                       help='Only verify current integration')
    parser.add_argument('--report', action='store_true',
                       help='Generate integration report')
    parser.add_argument('--force', action='store_true',
                       help='Force integration even if already done')
    
    args = parser.parse_args()
    
    try:
        integrator = CameraHALIntegrator(args.project_root)
        
        if args.verify_only:
            success = integrator.verify_integration()
            sys.exit(0 if success else 1)
        
        if args.report:
            report = integrator.create_integration_report()
            import json
            print(json.dumps(report, indent=2))
            sys.exit(0)
        
        if args.backup_only:
            success = integrator.backup_sconstruct()
            sys.exit(0 if success else 1)
        
        # Standard integration flow
        logger.info("🚀 Starting camera HAL build system integration")
        
        # Backup original files
        if not integrator.backup_sconstruct():
            logger.error("❌ Backup failed")
            sys.exit(1)
        
        # Check if already integrated
        if not args.force and integrator.verify_integration():
            logger.info("✅ Camera HAL already integrated (use --force to re-integrate)")
            sys.exit(0)
        
        # Perform integration steps
        integration_steps = [
            ("Camera HAL integration", integrator.integrate_camera_hal),
            ("Build options creation", integrator.create_build_options),
            ("Dependencies update", integrator.update_dependencies),
            ("Daemon build files update", integrator.update_daemon_build_files),
        ]
        
        for step_name, step_func in integration_steps:
            logger.info(f"🔧 {step_name}...")
            if not step_func():
                logger.error(f"❌ {step_name} failed")
                sys.exit(1)
        
        # Final verification
        if integrator.verify_integration():
            logger.info("🎉 Camera HAL build system integration completed successfully!")
            
            # Generate final report
            report = integrator.create_integration_report()
            logger.info("📊 Integration Report:")
            for check, status in report['integration_checks'].items():
                logger.info(f"   {check}: {'✅' if status else '❌'}")
            
            if report['recommendations']:
                logger.info("💡 Recommendations:")
                for rec in report['recommendations']:
                    logger.info(f"   - {rec}")
            
            sys.exit(0)
        else:
            logger.error("❌ Integration verification failed")
            sys.exit(1)
        
    except KeyboardInterrupt:
        logger.info("\n⚠️  Integration interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"❌ Unexpected error during integration: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
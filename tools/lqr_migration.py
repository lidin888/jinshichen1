#!/usr/bin/env python3
"""
EOP_LQR Migration Helper
Migrates from legacy EOPLQR to new EOPLQREnabled parameter
"""

import sys
import os
# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.params import Params
from common.swaglog import cloudlog


def migrate_lqr_parameters():
    """Migrate from legacy EOPLQR to new EOPLQREnabled parameter"""
    
    params = Params()
    
    try:
        # Check for old parameter
        old_value = params.get("EOPLQR")
        
        if old_value is not None:
            # Convert to boolean
            old_enabled = old_value.lower() == "true" or old_value == "1"
            
            # Set new parameter
            params.put_bool("EOPLQREnabled", old_enabled)
            
            # Remove old parameter
            params.remove("EOPLQR")
            
            cloudlog.info(f"Migrated EOPLQR parameter to EOPLQREnabled: {old_enabled}")
            print(f"✅ Successfully migrated EOPLQR to EOPLQREnabled: {old_enabled}")
            return True
        else:
            cloudlog.info("No legacy EOPLQR parameter found, nothing to migrate")
            print("ℹ️ No legacy EOPLQR parameter found, nothing to migrate")
            return False
            
    except Exception as e:
        cloudlog.error(f"Migration failed: {e}")
        print(f"❌ Migration failed: {e}")
        return False


def check_migration_status():
    """Check the current migration status"""
    
    params = Params()
    
    old_value = params.get("EOPLQR")
    new_value = params.get("EOPLQREnabled")
    
    print("\n📊 LQR Parameter Migration Status:")
    print(f"Legacy EOPLQR parameter: {'Found' if old_value is not None else 'Not found'}")
    print(f"New EOPLQREnabled parameter: {'Found' if new_value is not None else 'Not found'}")
    
    if old_value is not None:
        old_enabled = old_value.lower() == "true" or old_value == "1"
        print(f"Legacy value: {old_enabled} (raw: {old_value})")
    
    if new_value is not None:
        new_enabled = new_value.lower() == "true" or new_value == "1"
        print(f"New value: {new_enabled} (raw: {new_value})")
    
    return old_value is not None


def main():
    """Main migration function"""
    
    print("🔄 EOP_LQR Parameter Migration Tool")
    print("=" * 50)
    
    # Check current status
    has_legacy = check_migration_status()
    
    if has_legacy:
        print("\n⚠️ Legacy EOPLQR parameter found - migration needed")
        response = input("Proceed with migration? (y/N): ")
        
        if response.lower() == 'y':
            success = migrate_lqr_parameters()
            if success:
                print("\n🎉 Migration completed successfully!")
                print("The new EOP_LQR_Controller is ready to use.")
                print("Enable it with: EOPLQREnabled = true")
            else:
                print("\n❌ Migration failed - please check logs")
                sys.exit(1)
        else:
            print("\n⏸️ Migration cancelled")
    else:
        print("\n✅ No migration needed - system is ready")
        print("You can enable the new EOP_LQR_Controller with: EOPLQREnabled = true")


if __name__ == '__main__':
    main()
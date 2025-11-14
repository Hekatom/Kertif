"""
Master script to populate all database tables from CSV files
Usage: python utils/populate_all.py
"""

import os
import sys
import django
from datetime import datetime

# Setup Django environment
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "Kertif.settings")
django.setup()

# Define the order of execution (some tables may have dependencies)
POPULATION_SCRIPTS = [
    {
        'name': 'Languages',
        'module': 'utils.populate_languages',
        'function': 'populate_languages'
    },
    {
        'name': 'Countries',
        'module': 'utils.populate_countries',
        'function': 'populate_countries'
    },
    {
        'name': 'Duration Units',
        'module': 'utils.populate_duration_units',
        'function': 'populate_duration_units'
    },
    {
        'name': 'Course Types',
        'module': 'utils.populate_course_types',
        'function': 'populate_course_types'
    },
    {
        'name': 'Certificate Types',
        'module': 'utils.populate_certificate_types',
        'function': 'populate_certificate_types'
    },
    {
        'name': 'Certificate Statuses',
        'module': 'utils.populate_certificate_statuses',
        'function': 'populate_certificate_statuses'
    },
    {
        'name': 'Cart Item Types',
        'module': 'utils.populate_cart_item_types',
        'function': 'populate_cart_item_types'
    },
    {
        'name': 'Payment Methods',
        'module': 'utils.populate_payment_methods',
        'function': 'populate_payment_methods'
    },
    {
        'name': 'Payment Statuses',
        'module': 'utils.populate_payment_statuses',
        'function': 'populate_payment_statuses'
    },
    {
        'name': 'Verification Statuses',
        'module': 'utils.populate_verification_statuses',
        'function': 'populate_verification_statuses'
    },
]

def run_population_script(script_info):
    """
    Run a single population script and return its status
    """
    try:
        # Import the module dynamically
        module = __import__(script_info['module'], fromlist=[script_info['function']])
        populate_function = getattr(module, script_info['function'])
        
        # Run the population function
        populate_function()
        
        return {
            'name': script_info['name'],
            'success': True,
            'error': None
        }
    except Exception as e:
        return {
            'name': script_info['name'],
            'success': False,
            'error': str(e)
        }

def main():
    print("=" * 80)
    print("🚀 MASTER POPULATION SCRIPT")
    print("=" * 80)
    print(f"⏰ Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"📋 Total scripts to execute: {len(POPULATION_SCRIPTS)}")
    print("=" * 80)
    print()
    
    results = []
    
    for i, script_info in enumerate(POPULATION_SCRIPTS, 1):
        print(f"\n{'=' * 80}")
        print(f"📦 [{i}/{len(POPULATION_SCRIPTS)}] Populating: {script_info['name']}")
        print(f"{'=' * 80}")
        
        result = run_population_script(script_info)
        results.append(result)
        
        if result['success']:
            print(f"✅ {script_info['name']} completed successfully")
        else:
            print(f"❌ {script_info['name']} FAILED")
            print(f"   Error: {result['error']}")
    
    # Summary
    print("\n\n")
    print("=" * 80)
    print("📊 EXECUTION SUMMARY")
    print("=" * 80)
    
    successful = [r for r in results if r['success']]
    failed = [r for r in results if not r['success']]
    
    print(f"✅ Successful: {len(successful)}/{len(results)}")
    print(f"❌ Failed: {len(failed)}/{len(results)}")
    print(f"⏰ Finished at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    if successful:
        print("\n✅ Successfully populated:")
        for result in successful:
            print(f"   ✓ {result['name']}")
    
    if failed:
        print("\n❌ Failed to populate:")
        for result in failed:
            print(f"   ✗ {result['name']}")
            print(f"     Error: {result['error']}")
    
    print("\n" + "=" * 80)
    
    if failed:
        print("⚠️  Some scripts failed. Please check the errors above.")
        sys.exit(1)
    else:
        print("🎉 All population scripts completed successfully!")
        sys.exit(0)

if __name__ == "__main__":
    main()
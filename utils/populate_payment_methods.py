"""
Script to populate the PaymentMethod table from payment_methods.csv
Usage: python utils/populate_payment_methods.py
"""

import os
import sys
import django
import csv

# Setup Django environment (for standalone execution)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "Kertif.settings")
django.setup()

from payments.models import PaymentMethod

def populate_payment_methods():
    # Get the path to the CSV file
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    csv_path = os.path.join(base_dir, 'utils', 'payment_methods.csv')
    
    if not os.path.exists(csv_path):
        print(f"❌ Error: CSV file not found at {csv_path}")
        return
    
    created_count = 0
    updated_count = 0
    error_count = 0
    
    with open(csv_path, 'r', encoding='utf-8') as file:
        reader = csv.DictReader(file)
        
        for row in reader:
            try:
                # Convert is_active string to boolean
                is_active = row['is_active'].strip().lower() == 'true'
                
                # Use slug as the unique identifier
                payment_method, created = PaymentMethod.objects.update_or_create(
                    slug=row['slug'].strip(),
                    defaults={
                        'name': row['name'].strip(),
                        'is_active': is_active,
                        'description': row['description'].strip() if row['description'].strip() else None,
                    }
                )
                
                if created:
                    created_count += 1
                    print(f"✅ Created: {payment_method.name} ({payment_method.slug}) - Active: {payment_method.is_active}")
                else:
                    updated_count += 1
                    print(f"🔄 Updated: {payment_method.name} ({payment_method.slug}) - Active: {payment_method.is_active}")
                    
            except Exception as e:
                error_count += 1
                print(f"❌ Error processing row {row}: {str(e)}")
    
    print(f"\n📊 Summary:")
    print(f"   ✅ Created: {created_count}")
    print(f"   🔄 Updated: {updated_count}")
    print(f"   ❌ Errors: {error_count}")
    print(f"   📝 Total processed: {created_count + updated_count}")

if __name__ == "__main__":
    print("🚀 Starting PaymentMethod population...")
    populate_payment_methods()
    print("✨ Done!")
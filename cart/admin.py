from django.contrib import admin
from .models import CartItemType, Cart, CartItem


@admin.register(CartItemType)
class CartItemTypeAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'is_active']
    search_fields = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}
    list_filter = ['is_active']


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0
    readonly_fields = ['added_date', 'get_subtotal']
    
    def get_subtotal(self, obj):
        return f"${obj.get_subtotal()}"
    get_subtotal.short_description = 'Subtotal'


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = [
        'id',
        'user',
        'issuer_profile',
        'get_items_count',
        'get_total_display',
        'updated_date'
    ]
    list_filter = ['created_date', 'updated_date']
    search_fields = ['user__username', 'issuer_profile__name']
    readonly_fields = ['created_date', 'updated_date']
    inlines = [CartItemInline]
    
    def get_items_count(self, obj):
        return obj.get_items_count()
    get_items_count.short_description = 'Items'
    
    def get_total_display(self, obj):
        return f"${obj.get_total()}"
    get_total_display.short_description = 'Total'


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = [
        'id',
        'cart',
        'item_type',
        'is_activation_fee',
        'certificate',
        'quantity',
        'get_subtotal_display',
        'added_date'
    ]
    list_filter = ['is_activation_fee', 'item_type', 'added_date']
    search_fields = ['cart__user__username', 'certificate__course_name']
    readonly_fields = ['added_date']
    
    def get_subtotal_display(self, obj):
        return f"${obj.get_subtotal()}"
    get_subtotal_display.short_description = 'Subtotal'
# Sistema de Pagos Kertif

Sistema robusto e idempotente de pagos con MercadoPago Checkout API vía Orders.

## Características

- ✅ Integración completa con MercadoPago Orders API
- ✅ Idempotencia garantizada con `idempotency_key`
- ✅ Webhook para procesamiento automático
- ✅ Carrito de compras integrado
- ✅ Activación automática de cuentas
- ✅ Activación automática de certificados
- ✅ Logging completo
- ✅ Tests unitarios

## Flujo de Pago

1. Usuario agrega items al carrito
2. Va a checkout (`/payments/checkout/`)
3. Sistema crea orden en MercadoPago
4. Usuario es redirigido a MercadoPago
5. Usuario completa el pago
6. MercadoPago envía webhook
7. Sistema procesa el pago automáticamente
8. Cuenta/certificados se activan

## Idempotencia

El sistema garantiza idempotencia en tres niveles:

### 1. Idempotency Key en MercadoPago
```python
idempotency_key = f"{user_id}-{uuid.uuid4()}"
```

### 2. Unique constraint en order_id
```python
order_id = models.CharField(unique=True)
```

### 3. Verificación en proceso
```python
if payment.status.slug == 'approved':
    return  # Ya fue procesado
```

## Webhook

El webhook `/payments/webhook/` procesa notificaciones de MercadoPago.

### Seguridad
- Solo acepta POST de MercadoPago
- Valida firma de MercadoPago (TODO: implementar)
- Usa `select_for_update()` para evitar race conditions

### Testing Local
```bash
# Usar ngrok
ngrok http 8000

# Configurar URL en MercadoPago
https://xxxx.ngrok.io/payments/webhook/
```

## Comandos

### Verificar pagos pendientes
```bash
python manage.py check_pending_payments --hours=24
```

## Testing

### Tarjetas de Prueba (México)

| Tarjeta | Número | Resultado |
|---------|--------|-----------|
| Visa | 4075 5957 1648 3764 | Aprobado |
| Mastercard | 5474 9254 3267 0366 | Aprobado |
| Visa | 4013 5406 8274 6260 | Rechazado |

### Correr Tests
```bash
python manage.py test payments
```

## Monitoring

### Logs
```bash
tail -f payments.log
```

### Admin
- `/admin/payments/payment/` - Ver todos los pagos
- `/admin/payments/transaction/` - Ver transacciones

## Troubleshooting

### Pago no se procesa
1. Verificar webhook en logs
2. Verificar que MercadoPago esté enviando notificaciones
3. Correr `check_pending_payments`

### Cuenta no se activa
1. Verificar que `includes_activation_fee=True`
2. Ver logs de `process_approved_payment`
3. Verificar en admin que el pago esté aprobado

## Variables de Entorno
```env
MERCADOPAGO_PUBLIC_KEY=TEST-xxx
MERCADOPAGO_ACCESS_TOKEN=TEST-xxx
MERCADOPAGO_ENABLED=True
```
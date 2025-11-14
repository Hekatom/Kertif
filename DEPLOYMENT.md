# 🚀 Guía de Deployment - Kertif

Esta guía detalla los pasos necesarios para realizar un deployment exitoso de la plataforma Kertif.

---

## 📋 Prerequisitos

- Python 3.8 o superior
- Actualmente SQLite, más adelante, PostgreSQL (o el motor de base de datos que estés usando)
- Git
- Acceso a las credenciales de servicios externos (LinkedIn, Google, MercadoPago)

---

## 🔧 Pasos de Deployment

### 1️⃣ Clonar el Repositorio

```bash
git clone <url-del-repositorio>
cd Kertif
```

### 2️⃣ Crear y Activar Entorno Virtual

#### En Windows (PowerShell):
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

#### En Linux/Mac:
```bash
python3 -m venv venv
source venv/bin/activate
```

### 3️⃣ Instalar Dependencias

```bash
pip install -r requirements.txt
```

### 4️⃣ Configurar Base de Datos

1. **Crear la base de datos** (ejemplo con PostgreSQL):
```sql
CREATE DATABASE kertif_db;
CREATE USER kertif_user WITH PASSWORD 'tu_password_seguro';
GRANT ALL PRIVILEGES ON DATABASE kertif_db TO kertif_user;
```

2. **Configurar archivo `.env`**:
Crear un archivo `.env` en la raíz del proyecto con las siguientes variables:

```env
# Django Configuration
SECRET_KEY=tu_secret_key_aqui
DEBUG=False
ALLOWED_HOSTS=tu-dominio.com,www.tu-dominio.com

# Database Configuration
DB_NAME=kertif_db
DB_USER=kertif_user
DB_PASSWORD=tu_password_seguro
DB_HOST=localhost
DB_PORT=5432

# LinkedIn OAuth
LINKEDIN_CLIENT_ID=tu_linkedin_client_id
LINKEDIN_CLIENT_SECRET=tu_linkedin_client_secret
LINKEDIN_REDIRECT_URI=https://tu-dominio.com/auth/linkedin/callback

# Google OAuth
GOOGLE_CLIENT_ID=tu_google_client_id
GOOGLE_CLIENT_SECRET=tu_google_client_secret
GOOGLE_REDIRECT_URI=https://tu-dominio.com/auth/google/callback

# MercadoPago
MERCADOPAGO_ACCESS_TOKEN=tu_mercadopago_access_token
MERCADOPAGO_PUBLIC_KEY=tu_mercadopago_public_key
MERCADOPAGO_WEBHOOK_SECRET=tu_webhook_secret

# Pricing Configuration
VERIFICATION_PRICE=99.00
CERTIFICATE_PRICE=49.00
CERTIFICATE_WITH_VERIFICATION_PRICE=139.00
```

3. **Ejecutar migraciones**:
```bash
python manage.py makemigrations
python manage.py migrate
```

### 5️⃣ Pre-poblar la Base de Datos

Ejecutar el script maestro de población de datos:

```bash
python .\utils\populate_all.py
```

Este script poblará automáticamente las siguientes tablas:
- ✅ Languages (Idiomas)
- ✅ Countries (Países)
- ✅ Duration Units (Unidades de duración)
- ✅ Course Types (Tipos de curso)
- ✅ Certificate Types (Tipos de certificado)
- ✅ Certificate Statuses (Estados de certificado)
- ✅ Cart Item Types (Tipos de ítem de carrito)
- ✅ Payment Methods (Métodos de pago)
- ✅ Payment Statuses (Estados de pago)
- ✅ Verification Statuses (Estados de verificación)

**Nota**: Si algún script falla, el resto continuará ejecutándose. Revisa el resumen al final para identificar errores.

### 6️⃣ Crear Usuario Administrador

```bash
python manage.py createsuperuser
```

Sigue las instrucciones para crear tu cuenta de administrador.

### 7️⃣ Configurar Dominio en Settings

Editar `Kertif/settings.py` y agregar el dominio a `ALLOWED_HOSTS`:

```python
ALLOWED_HOSTS = [
    'tu-dominio.com',
    'www.tu-dominio.com',
    'localhost',
    '127.0.0.1',
]
```

También configurar `CSRF_TRUSTED_ORIGINS`:

```python
CSRF_TRUSTED_ORIGINS = [
    'https://tu-dominio.com',
    'https://www.tu-dominio.com',
]
```

### 8️⃣ Recolectar Archivos Estáticos

```bash
python manage.py collectstatic --noinput
```

### 9️⃣ Actualizar URIs en Servicios Externos

#### 🔵 LinkedIn Developers Console
1. Ir a https://www.linkedin.com/developers/apps
2. Seleccionar tu aplicación
3. En "Auth" → "Redirect URLs", agregar:
   - `https://tu-dominio.com/auth/linkedin/callback`
4. Guardar cambios

#### 🔴 Google Cloud Console
1. Ir a https://console.cloud.google.com/
2. Navegar a "APIs & Services" → "Credentials"
3. Seleccionar tu OAuth 2.0 Client ID
4. En "Authorized redirect URIs", agregar:
   - `https://tu-dominio.com/auth/google/callback`
5. Guardar cambios

#### 💙 MercadoPago
1. Ir a https://www.mercadopago.com.mx/developers/panel/app
2. Seleccionar tu aplicación
3. En "Webhooks" o "Notifications", configurar:
   - URL de notificación: `https://tu-dominio.com/payments/webhook/`
4. Copiar el Webhook Secret y actualizarlo en `.env`
5. Guardar cambios

### 🔟 Reiniciar Servicios

#### Si usas Gunicorn:
```bash
sudo systemctl restart gunicorn
sudo systemctl restart nginx
```

#### Si usas otro servidor, sigue sus instrucciones específicas de reinicio.

---

## ✅ Verificación Post-Deployment

Después del deployment, verifica que todo funcione correctamente:

- [ ] La aplicación carga correctamente en el dominio
- [ ] El login con LinkedIn funciona
- [ ] El login con Google funciona
- [ ] Los pagos con MercadoPago funcionan
- [ ] Los webhooks de MercadoPago se reciben correctamente
- [ ] El panel de administración es accesible en `/admin`
- [ ] Los archivos estáticos se cargan correctamente
- [ ] Los datos pre-poblados están en la base de datos

---

## 🔧 Troubleshooting

### Error: "No module named 'X'"
```bash
pip install -r requirements.txt --force-reinstall
```

### Error: "CSRF verification failed"
Verificar que `CSRF_TRUSTED_ORIGINS` en `settings.py` incluye el dominio correcto.

### Error en populate_all.py
Ejecutar scripts individuales para identificar el problema:
```bash
python .\utils\populate_languages.py
python .\utils\populate_countries.py
# etc...
```

### Error de conexión a base de datos
Verificar las credenciales en `.env` y que el servicio de base de datos esté corriendo.

---

## 📞 Soporte

Si encuentras problemas durante el deployment, contacta al equipo de desarrollo o revisa los logs:

```bash
# Ver logs de Django
python manage.py runserver --noreload

# Ver logs de Gunicorn (si aplica)
sudo journalctl -u gunicorn -f

# Ver logs de Nginx (si aplica)
sudo tail -f /var/log/nginx/error.log
```

---

## 🔒 Seguridad

**⚠️ IMPORTANTE:**
- Nunca commitear el archivo `.env` al repositorio
- Usar contraseñas seguras para la base de datos
- Mantener `DEBUG=False` en producción
- Configurar un firewall apropiado
- Usar HTTPS en producción
- Rotar las claves API periódicamente

---

## 📝 Notas Adicionales

- Asegúrate de tener backups regulares de la base de datos
- Mantén un registro de cambios (changelog) actualizado
- Documenta cualquier configuración personalizada específica del servidor
- Revisa y actualiza las dependencias regularmente con `pip list --outdated`

---

**Última actualización**: Noviembre 2025
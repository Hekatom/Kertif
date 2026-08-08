"""
Seeds the StaticPage records for Privacy Policy and Terms & Conditions.
Compliant with: LFPDPPP (Mexico), GDPR (EU), FTC/COPPA (US).
Run: python manage.py create_static_pages
Idempotent — safe to run multiple times (uses update_or_create by slug).
"""
from django.core.management.base import BaseCommand
from static_pages.models import StaticPage

PRIVACY_CONTENT = """
<div style="max-width:860px;margin:0 auto;font-family:system-ui,sans-serif;line-height:1.7;color:#1e293b;">

<p style="background:#fef3c7;border-left:4px solid #f59e0b;padding:1rem;border-radius:4px;margin-bottom:2rem;">
<strong>Última actualización:</strong> Junio de 2026. Este Aviso de Privacidad aplica a todos los usuarios de la plataforma Kertif, independientemente de su país de residencia. Cumple con la Ley Federal de Protección de Datos Personales en Posesión de los Particulares (LFPDPPP) de México, el Reglamento General de Protección de Datos de la Unión Europea (GDPR), y la Ley de Protección de la Privacidad en Línea de los Niños de los Estados Unidos (COPPA).
</p>

<h2>1. Responsable del Tratamiento</h2>
<p>El responsable del tratamiento de sus datos personales es <strong>Kertif</strong>, con correo electrónico de contacto: <a href="mailto:privacidad@kertif.com">privacidad@kertif.com</a>.</p>
<p>Para efectos del GDPR, Kertif actúa como <em>controlador de datos</em> (data controller) respecto de los datos de sus usuarios registrados, y como <em>encargado de datos</em> (data processor) respecto de los datos de destinatarios de certificados que los emisores cargan en la plataforma.</p>

<h2>2. Datos Personales que Recabamos</h2>

<h3>2.1 Datos de Registro y Perfil</h3>
<ul>
  <li><strong>Dirección de correo electrónico</strong> — Identificación única, login, notificaciones.</li>
  <li><strong>Nombre y apellidos</strong> — Identificación en la plataforma y en certificados.</li>
  <li><strong>Fotografía de perfil</strong> — Opcional. Aparece en certificados y perfil público.</li>
  <li><strong>Número de teléfono y código de país</strong> — Opcional. Dato de contacto.</li>
  <li><strong>Sitio web / perfil de LinkedIn</strong> — Opcional. Mostrado en perfil público.</li>
  <li><strong>Nombre de organización (emisores)</strong> — Identidad profesional del emisor.</li>
</ul>

<h3>2.2 Datos de Destinatarios de Certificados (cargados por Emisores)</h3>
<p>Los emisores registrados proporcionan los siguientes datos de los destinatarios de certificados:</p>
<ul>
  <li>Nombre completo, apellidos y correo electrónico.</li>
  <li>Número de teléfono (opcional).</li>
  <li>Identificación oficial (CURP, RFC, número de INE u otro) — <strong>Dato sensible</strong>.</li>
  <li>Fotografía (opcional, en sustitución de la foto de perfil registrada).</li>
</ul>
<p>Los emisores son responsables de contar con el consentimiento o la base legal adecuada antes de proporcionar estos datos a Kertif. Kertif actúa como encargado del tratamiento en este contexto.</p>

<h3>2.3 Datos de Verificación de Identidad (Emisores)</h3>
<p>Los emisores que opten por el proceso de verificación de identidad proporcionan:</p>
<ul>
  <li><strong>Nombre completo legal</strong>.</li>
  <li><strong>Imagen de identificación oficial</strong> (credencial de elector, pasaporte u otro) — <strong>Dato sensible</strong>.</li>
  <li><strong>Comprobante de domicilio</strong> — <strong>Dato sensible</strong>.</li>
</ul>
<p>Estos datos se tratan con base en el consentimiento expreso del titular, conforme al artículo 9 de la LFPDPPP y el artículo 9(2)(a) del GDPR para datos especialmente sensibles.</p>

<h3>2.4 Datos de Digitalización de Certificados (Destinatarios)</h3>
<ul>
  <li>Archivo del certificado físico (PDF, imagen u otro formato).</li>
  <li>Nombre del curso o programa.</li>
  <li>Correo electrónico y teléfono de contacto.</li>
</ul>

<h3>2.5 Datos de Pago</h3>
<p>Los pagos son procesados por <strong>MercadoPago</strong>. Kertif <strong>no almacena</strong> datos de tarjetas de crédito/débito ni información bancaria. Kertif conserva únicamente: montos de transacción, estado del pago, identificadores de referencia y metadatos de auditoría.</p>

<h3>2.6 Datos de Uso y Cookies</h3>
<p>Kertif utiliza exclusivamente <strong>cookies esenciales</strong>:</p>
<ul>
  <li><strong>Cookie de sesión</strong> — Mantiene la sesión iniciada durante la navegación. Se elimina al cerrar el navegador (salvo que se elija "recordar sesión").</li>
  <li><strong>Token CSRF</strong> — Protege contra ataques de falsificación de solicitudes entre sitios. Esencial para la seguridad.</li>
</ul>
<p>Kertif <strong>no utiliza</strong> cookies de rastreo, publicidad, análisis de terceros (Google Analytics u otros), ni cookies de redes sociales. No existe perfilamiento automatizado basado en cookies.</p>

<h3>2.7 Datos de Contacto (Formulario de la Página Principal)</h3>
<ul>
  <li>Nombre, empresa (opcional), correo electrónico, teléfono (opcional), y mensaje.</li>
</ul>

<h2>3. Finalidades del Tratamiento</h2>

<h3>3.1 Finalidades Primarias (necesarias para prestar el servicio)</h3>
<ul>
  <li>Crear y gestionar cuentas de usuario.</li>
  <li>Emitir, gestionar, verificar y compartir certificados digitales.</li>
  <li>Procesar pagos de activación y emisión de certificados.</li>
  <li>Verificar la identidad de emisores (proceso KYC voluntario).</li>
  <li>Enviar notificaciones relacionadas con el servicio (vinculación de certificados, solicitudes de revinculación, actualizaciones de cuenta).</li>
  <li>Cumplir con obligaciones legales y fiscales (conservación de registros contables).</li>
</ul>

<h3>3.2 Finalidades Secundarias (requieren consentimiento expreso)</h3>
<ul>
  <li>Envío de comunicaciones comerciales sobre nuevas funcionalidades de Kertif.</li>
</ul>
<p>Puede oponerse a las finalidades secundarias enviando un correo a <a href="mailto:privacidad@kertif.com">privacidad@kertif.com</a>. Su negativa no afectará el acceso al servicio principal.</p>

<h2>4. Fundamentos Legales del Tratamiento</h2>
<table border="1" cellpadding="8" cellspacing="0" style="width:100%;border-collapse:collapse;font-size:.9rem;">
  <thead style="background:#0f2d6e;color:#fff;">
    <tr><th>Datos</th><th>Base legal (LFPDPPP)</th><th>Base legal (GDPR Art. 6)</th></tr>
  </thead>
  <tbody>
    <tr><td>Registro y perfil</td><td>Art. 8 — Consentimiento / ejecución de contrato</td><td>Art. 6(1)(b) — Ejecución de contrato</td></tr>
    <tr><td>Datos de pago</td><td>Art. 8 — Ejecución de contrato</td><td>Art. 6(1)(b) — Ejecución de contrato</td></tr>
    <tr><td>Datos de destinatarios de certs</td><td>Art. 8 — Consentimiento del emisor como responsable</td><td>Art. 6(1)(f) — Interés legítimo del emisor</td></tr>
    <tr><td>Documentos de verificación (ID, domicilio)</td><td>Art. 9 — Consentimiento expreso para datos sensibles</td><td>Art. 9(2)(a) — Consentimiento explícito</td></tr>
    <tr><td>Registros fiscales/contables</td><td>Obligación legal (LIVA, CFF)</td><td>Art. 6(1)(c) — Obligación legal</td></tr>
    <tr><td>Comunicaciones comerciales</td><td>Consentimiento expreso</td><td>Art. 6(1)(a) — Consentimiento</td></tr>
  </tbody>
</table>

<h2>5. Terceros con Quienes Compartimos Datos</h2>
<table border="1" cellpadding="8" cellspacing="0" style="width:100%;border-collapse:collapse;font-size:.9rem;">
  <thead style="background:#0f2d6e;color:#fff;">
    <tr><th>Tercero</th><th>Propósito</th><th>Datos compartidos</th><th>País</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>MercadoPago</strong></td><td>Procesamiento de pagos</td><td>Nombre, email, monto, referencia</td><td>México / Argentina</td></tr>
    <tr><td><strong>Google LLC</strong></td><td>Autenticación OAuth (opcional)</td><td>Email, nombre, foto de perfil</td><td>Estados Unidos</td></tr>
    <tr><td><strong>LinkedIn Corporation</strong></td><td>Autenticación OAuth (opcional)</td><td>Email, nombre</td><td>Estados Unidos</td></tr>
  </tbody>
</table>
<p>Las transferencias a EE.UU. se realizan con base en las cláusulas contractuales estándar aprobadas por la Comisión Europea (GDPR) y bajo los acuerdos de privacidad aplicables. Kertif no vende, renta ni comparte datos personales con fines comerciales a terceros no mencionados.</p>

<h2>6. Plazos de Conservación de Datos</h2>
<table border="1" cellpadding="8" cellspacing="0" style="width:100%;border-collapse:collapse;font-size:.9rem;">
  <thead style="background:#0f2d6e;color:#fff;">
    <tr><th>Categoría</th><th>Plazo</th><th>Justificación</th></tr>
  </thead>
  <tbody>
    <tr><td>Cuenta y perfil de usuario</td><td>Hasta solicitud de cancelación + 30 días</td><td>Prestación del servicio</td></tr>
    <tr><td>Registros de pagos y facturas</td><td>10 años desde la transacción</td><td>Obligación fiscal (LIVA, CFF Mexico, art. 30 CFF)</td></tr>
    <tr><td>Certificados emitidos</td><td>Indefinido (anonimizados si se solicita cancelación)</td><td>Integridad del historial de emisión del emisor</td></tr>
    <tr><td>Documentos de verificación (ID, domicilio)</td><td>Hasta resolución de la verificación + 12 meses</td><td>Proceso de revisión interna</td></tr>
    <tr><td>Archivos de certificados digitalizados</td><td>Hasta solicitud de cancelación del titular</td><td>Prestación del servicio</td></tr>
    <tr><td>Solicitudes de contacto</td><td>12 meses</td><td>Seguimiento comercial razonable</td></tr>
    <tr><td>Sesiones / cookies</td><td>Sesión actual (o 30 días si "recordar sesión")</td><td>Funcionamiento técnico</td></tr>
  </tbody>
</table>

<h2>7. Derechos del Titular de los Datos</h2>

<h3>7.1 Derechos conforme a la LFPDPPP (México) — Derechos ARCO</h3>
<ul>
  <li><strong>Acceso:</strong> Conocer qué datos personales tenemos y cómo los tratamos.</li>
  <li><strong>Rectificación:</strong> Corregir datos inexactos o incompletos.</li>
  <li><strong>Cancelación:</strong> Solicitar la eliminación de sus datos cuando ya no sean necesarios.</li>
  <li><strong>Oposición:</strong> Oponerse al tratamiento de sus datos para finalidades específicas.</li>
</ul>
<p>Tiempo de respuesta: <strong>20 días hábiles</strong> a partir de la recepción de la solicitud.</p>

<h3>7.2 Derechos adicionales conforme al GDPR (Unión Europea)</h3>
<ul>
  <li><strong>Derecho de supresión ("derecho al olvido"):</strong> Solicitar la eliminación de sus datos.</li>
  <li><strong>Derecho a la portabilidad:</strong> Recibir sus datos en un formato estructurado y legible por máquina.</li>
  <li><strong>Derecho a la limitación del tratamiento:</strong> Restringir cómo usamos sus datos.</li>
  <li><strong>Derechos relativos a la toma de decisiones automatizadas.</strong></li>
</ul>
<p>Tiempo de respuesta: <strong>30 días calendario</strong>, ampliables a 90 en casos complejos.</p>

<h3>7.3 Cómo ejercer sus derechos</h3>
<p>Envíe su solicitud a <a href="mailto:privacidad@kertif.com">privacidad@kertif.com</a> indicando:</p>
<ol>
  <li>Nombre completo y correo electrónico asociado a su cuenta.</li>
  <li>Tipo de derecho que desea ejercer.</li>
  <li>Descripción clara de lo que solicita.</li>
  <li>Copia de su identificación oficial (para verificar su identidad).</li>
</ol>

<h3>7.4 Autoridades reguladoras</h3>
<ul>
  <li><strong>México:</strong> Instituto Nacional de Transparencia, Acceso a la Información y Protección de Datos Personales (INAI) — <a href="https://home.inai.org.mx" target="_blank">home.inai.org.mx</a></li>
  <li><strong>Unión Europea:</strong> Autoridad de supervisión del país de residencia del titular.</li>
  <li><strong>Estados Unidos:</strong> Federal Trade Commission (FTC) — <a href="https://www.ftc.gov" target="_blank">ftc.gov</a></li>
</ul>

<h2>8. Menores de Edad</h2>
<p><strong>Kertif está dirigido exclusivamente a personas mayores de 13 años.</strong> No recopilamos conscientemente datos de menores de 13 años. Si es usted padre, madre o tutor legal y cree que su hijo menor de 13 años ha proporcionado datos personales a Kertif, contáctenos inmediatamente a <a href="mailto:privacidad@kertif.com">privacidad@kertif.com</a> para proceder a su eliminación.</p>
<p>Esta restricción cumple con la <strong>Ley COPPA</strong> de Estados Unidos (Children's Online Privacy Protection Act) y con las disposiciones del GDPR relativas al consentimiento de menores. Asimismo, los emisores registrados en Kertif <strong>no pueden emitir certificados</strong> a personas menores de 13 años.</p>

<h2>9. Seguridad de los Datos</h2>
<p>Kertif implementa medidas técnicas y organizativas para proteger sus datos personales, incluyendo:</p>
<ul>
  <li>Transmisión cifrada mediante HTTPS/TLS.</li>
  <li>Tokens CSRF para protección contra ataques de falsificación.</li>
  <li>Contraseñas almacenadas mediante algoritmos de hash seguros (Django PBKDF2).</li>
  <li>Acceso a datos personales sensibles (documentos de verificación) restringido exclusivamente al personal autorizado de Kertif.</li>
</ul>
<p>En caso de una violación de datos que afecte sus derechos, Kertif le notificará en los plazos exigidos por la ley aplicable (72 horas bajo el GDPR, plazo razonable bajo la LFPDPPP).</p>

<h2>10. Cambios a este Aviso de Privacidad</h2>
<p>Kertif podrá actualizar este aviso para reflejar cambios en la plataforma, en la legislación aplicable o en las prácticas de privacidad. Cualquier cambio sustancial será notificado por correo electrónico a los usuarios registrados con al menos 30 días de anticipación. La versión vigente siempre estará disponible en esta página.</p>

<h2>11. Contacto</h2>
<p>Para cualquier consulta, solicitud de derechos o denuncia relacionada con el tratamiento de sus datos personales:</p>
<ul>
  <li><strong>Correo electrónico:</strong> <a href="mailto:privacidad@kertif.com">privacidad@kertif.com</a></li>
  <li><strong>Formulario de contacto:</strong> disponible en la página principal de Kertif.</li>
</ul>

</div>
"""

TERMS_CONTENT = """
<div style="max-width:860px;margin:0 auto;font-family:system-ui,sans-serif;line-height:1.7;color:#1e293b;">

<p style="background:#fef3c7;border-left:4px solid #f59e0b;padding:1rem;border-radius:4px;margin-bottom:2rem;">
<strong>Última actualización:</strong> Junio de 2026. Al crear una cuenta o utilizar los servicios de Kertif, el usuario acepta íntegramente los presentes Términos y Condiciones.
</p>

<h2>1. Descripción del Servicio</h2>
<p>Kertif es una plataforma en línea que permite a instituciones e individuos (en adelante, "Emisores") crear y emitir certificados digitales verificables, y a personas físicas (en adelante, "Receptores") recibirlos, gestionar y compartirlos públicamente. El servicio incluye también la digitalización de certificados físicos existentes.</p>

<h2>2. Restricción de Edad</h2>
<p><strong>El uso de Kertif está restringido a personas de 13 años o más.</strong> Al registrarse, el usuario declara bajo protesta de decir verdad que tiene 13 años de edad o más. Si Kertif detecta o recibe notificación de que un usuario es menor de 13 años, procederá a la eliminación inmediata de su cuenta y todos sus datos, sin previo aviso.</p>
<p>Los Emisores se comprometen expresamente a <strong>no emitir certificados a personas menores de 13 años</strong>. El incumplimiento de esta obligación puede resultar en la suspensión o cancelación de la cuenta del Emisor sin derecho a reembolso.</p>

<h2>3. Registro y Cuenta de Usuario</h2>
<p>3.1. El usuario es responsable de mantener la confidencialidad de sus credenciales de acceso.</p>
<p>3.2. El usuario notificará a Kertif de inmediato ante cualquier uso no autorizado de su cuenta.</p>
<p>3.3. Kertif no será responsable de los daños derivados del incumplimiento de estas obligaciones por parte del usuario.</p>
<p>3.4. Cada usuario crea automáticamente un perfil de Emisor y un perfil de Receptor. Ambos deben completarse para acceder a las funciones de la plataforma.</p>

<h2>4. Obligaciones del Emisor</h2>
<p>4.1. El Emisor garantiza que los certificados que emite son auténticos, corresponden a cursos o programas reales impartidos, y que los datos de los destinatarios son correctos.</p>
<p>4.2. El Emisor es responsable de contar con el consentimiento o la base legal adecuada para proporcionar datos personales de terceros (destinatarios) a Kertif.</p>
<p>4.3. El Emisor se compromete a no emitir certificados fraudulentos, falsos o engañosos.</p>
<p>4.4. El Emisor acepta que Kertif puede rechazar, suspender o cancelar la emisión de certificados que violen estas condiciones.</p>
<p>4.5. El uso de Kertif por parte del Emisor no otorga ninguna certificación oficial o reconocimiento gubernamental por parte de Kertif. La validez oficial de los certificados depende exclusivamente de las credenciales y autorizaciones del propio Emisor.</p>

<h2>5. Tarifas y Pagos</h2>
<p>5.1. <strong>Cuota de activación:</strong> Los Emisores deben pagar una cuota única de activación para comenzar a emitir certificados. Esta cuota no es reembolsable una vez que la cuenta ha sido activada.</p>
<p>5.2. <strong>Cuota por certificado:</strong> Cada certificado emitido tiene un costo individual. Este costo queda fijado al momento de agregar el certificado al carrito y puede estar sujeto a descuentos mediante cupones.</p>
<p>5.3. <strong>Digitalización:</strong> Los Receptores pueden pagar por digitalizar certificados físicos existentes, con tarifas individuales o en paquetes.</p>
<p>5.4. Los pagos son procesados por <strong>MercadoPago</strong>. Kertif no almacena datos de tarjetas de crédito/débito.</p>
<p>5.5. En caso de pago rechazado o fallido, el servicio no se prestará hasta que el pago sea completado exitosamente.</p>
<p>5.6. <strong>Política de reembolsos:</strong> Las cuotas de activación no son reembolsables. Los pagos por emisión de certificados solo pueden ser reembolsados si el certificado no ha sido activado y se solicita dentro de los 30 días naturales siguientes al pago. Para solicitar un reembolso, contacte a <a href="mailto:contacto@kertif.com">contacto@kertif.com</a>.</p>

<h2>6. Propiedad Intelectual</h2>
<p>6.1. El software, diseño, logotipos y contenido de la plataforma Kertif son propiedad de Kertif y están protegidos por las leyes de propiedad intelectual aplicables.</p>
<p>6.2. El Emisor conserva todos los derechos sobre el contenido de los cursos y certificados que crea. Al subirlos a Kertif, otorga a Kertif una licencia limitada, no exclusiva y revocable para alojar, mostrar y transmitir dicho contenido con el propósito de prestar el servicio.</p>
<p>6.3. El contenido de los certificados (nombres, fechas, imágenes) pertenece al Emisor y, en lo que respecta a datos personales, al titular de dichos datos.</p>

<h2>7. Privacidad y Tratamiento de Datos</h2>
<p>El tratamiento de datos personales se rige por nuestra <a href="/pages/privacy/">Política de Privacidad</a>, que forma parte integrante de estos Términos y Condiciones. El usuario declara haberla leído y aceptado.</p>

<h2>8. Limitación de Responsabilidad</h2>
<p>8.1. Kertif proporciona la plataforma tecnológica para la emisión de certificados digitales pero <strong>no certifica, valida ni garantiza</strong> la autenticidad, precisión o validez oficial de los contenidos de los certificados emitidos por los Emisores.</p>
<p>8.2. Kertif no será responsable por daños indirectos, incidentales, especiales o consecuentes derivados del uso o imposibilidad de uso de la plataforma.</p>
<p>8.3. La responsabilidad total de Kertif ante cualquier reclamación no excederá el monto pagado por el usuario en los últimos 12 meses.</p>
<p>8.4. Kertif no será responsable por interrupciones del servicio debidas a mantenimiento, causas de fuerza mayor, fallas de terceros proveedores o ataques cibernéticos.</p>

<h2>9. Conductas Prohibidas</h2>
<p>Está prohibido:</p>
<ul>
  <li>Usar la plataforma para emitir certificados falsos o engañosos.</li>
  <li>Suplantar la identidad de otra persona o institución.</li>
  <li>Intentar acceder a cuentas o datos de otros usuarios sin autorización.</li>
  <li>Usar la plataforma para actividades ilegales o que violen derechos de terceros.</li>
  <li>Realizar ingeniería inversa sobre el software de Kertif.</li>
  <li>Emitir certificados a menores de 13 años.</li>
</ul>

<h2>10. Suspensión y Cancelación</h2>
<p>10.1. El usuario puede cancelar su cuenta en cualquier momento desde la configuración de su perfil.</p>
<p>10.2. Kertif puede suspender o cancelar cuentas que violen estos Términos, previa notificación (salvo en casos graves donde la suspensión puede ser inmediata).</p>
<p>10.3. Tras la cancelación, los datos del usuario serán tratados conforme a la Política de Privacidad y los plazos de retención legalmente exigidos.</p>

<h2>11. Modificaciones al Servicio y a estos Términos</h2>
<p>Kertif puede modificar estos Términos en cualquier momento. Los cambios sustanciales serán notificados con al menos 30 días de anticipación por correo electrónico. El uso continuado de la plataforma tras la notificación implica la aceptación de los nuevos términos.</p>

<h2>12. Ley Aplicable y Jurisdicción</h2>
<p>Estos Términos se rigen por las leyes de los <strong>Estados Unidos Mexicanos</strong>. Para la resolución de controversias, las partes se someten a la jurisdicción de los tribunales competentes de la Ciudad de México, sin perjuicio de los derechos que correspondan a los usuarios en su país de residencia conforme a la legislación local aplicable (incluyendo el GDPR para residentes en la UE y las leyes estatales y federales aplicables para residentes en EE.UU.).</p>

<h2>13. Contacto</h2>
<p>Para cualquier consulta sobre estos Términos: <a href="mailto:contacto@kertif.com">contacto@kertif.com</a></p>

</div>
"""


class Command(BaseCommand):
    help = 'Seeds Privacy Policy and Terms & Conditions StaticPage records.'

    def handle(self, *args, **options):
        pages = [
            {
                'slug': 'privacy',
                'title': 'Política de Privacidad y Aviso de Privacidad',
                'content': PRIVACY_CONTENT,
            },
            {
                'slug': 'terms',
                'title': 'Términos y Condiciones',
                'content': TERMS_CONTENT,
            },
        ]

        for page in pages:
            obj, created = StaticPage.objects.update_or_create(
                slug=page['slug'],
                defaults={'title': page['title'], 'content': page['content']},
            )
            action = 'Created' if created else 'Updated'
            self.stdout.write(self.style.SUCCESS(
                f'{action}: StaticPage slug={page["slug"]!r}'
            ))

        self.stdout.write(self.style.SUCCESS('Done.'))

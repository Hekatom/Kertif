# payments/services.py
import requests
import uuid
from django.conf import settings
from decimal import Decimal
from typing import Dict, Optional
import logging

logger = logging.getLogger(__name__)

class MercadoPagoService:
    """Servicio para interactuar con MercadoPago usando Orders API"""
    
    def __init__(self):
        self.access_token = settings.MERCADOPAGO_ACCESS_TOKEN
        self.base_url = "https://api.mercadopago.com/v1"
    
    def create_order(self, order_data: Dict) -> Dict:
        """
        Crea una order en MercadoPago usando la API REST directamente
        
        Args:
            order_data: Dict con la información de la order
        
        Returns:
            Dict con la respuesta de MercadoPago
        """
        try:
            url = f"{self.base_url}/orders"
            
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.access_token}",
                "X-Idempotency-Key": order_data.get('idempotency_key', str(uuid.uuid4()))
            }
            
            # Preparar payload según documentación de MP
            payload = {
                "type": order_data['type'],
                "processing_mode": order_data['processing_mode'],
                "total_amount": order_data['total_amount'],
                "external_reference": order_data['external_reference'],
                "payer": order_data['payer'],
                "transactions": order_data['transactions']
            }
            
            logger.info(f"Creando order con URL: {url}")
            logger.info(f"Payload: {payload}")
            
            response = requests.post(url, json=payload, headers=headers)
            
            result = {
                'status': response.status_code,
                'response': response.json() if response.content else {}
            }
            
            logger.info(f"Order creada: {result}")
            
            return result
            
        except Exception as e:
            logger.error(f"Error al crear order en MercadoPago: {str(e)}")
            raise
    
    def get_order(self, order_id: str) -> Optional[Dict]:
        """
        Obtiene información de una order
        
        Args:
            order_id: ID de la order en MercadoPago
        
        Returns:
            Dict con la información de la order o None
        """
        try:
            url = f"{self.base_url}/orders/{order_id}"
            
            headers = {
                "Authorization": f"Bearer {self.access_token}"
            }
            
            response = requests.get(url, headers=headers)
            
            if response.status_code == 200:
                return response.json()
            
            logger.warning(f"No se pudo obtener la order {order_id}: {response.status_code}")
            return None
            
        except Exception as e:
            logger.error(f"Error al obtener order {order_id}: {str(e)}")
            return None
    
    def get_payment(self, payment_id: str) -> Optional[Dict]:
        """
        Obtiene información de un pago
        
        Args:
            payment_id: ID del pago en MercadoPago
        
        Returns:
            Dict con la información del pago o None
        """
        try:
            url = f"{self.base_url}/payments/{payment_id}"
            
            headers = {
                "Authorization": f"Bearer {self.access_token}"
            }
            
            response = requests.get(url, headers=headers)
            
            if response.status_code == 200:
                return response.json()
            
            logger.warning(f"No se pudo obtener el pago {payment_id}: {response.status_code}")
            return None
            
        except Exception as e:
            logger.error(f"Error al obtener pago {payment_id}: {str(e)}")
            return None
    
    def refund_order(self, order_id: str, transaction_id: Optional[str] = None, 
                    amount: Optional[Decimal] = None) -> Dict:
        """
        Reembolsa una order (total o parcial)
        
        Args:
            order_id: ID de la order
            transaction_id: ID de la transacción específica (requerido para reembolso parcial)
            amount: Monto a reembolsar (None = reembolso total)
        
        Returns:
            Dict con la respuesta de MercadoPago
        """
        try:
            url = f"{self.base_url}/payments/{transaction_id}/refunds"
            
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.access_token}"
            }
            
            payload = {}
            if amount is not None:
                payload['amount'] = float(amount)
            
            logger.info(f"Reembolsando payment {transaction_id}: {payload}")
            
            response = requests.post(url, json=payload, headers=headers)
            
            result = {
                'status': response.status_code,
                'response': response.json() if response.content else {}
            }
            
            logger.info(f"Reembolso procesado: {result}")
            
            return result
            
        except Exception as e:
            logger.error(f"Error al reembolsar: {str(e)}")
            raise
    
    def process_webhook(self, data: Dict) -> Dict:
        """
        Procesa la notificación del webhook
        
        Args:
            data: Datos del webhook
        
        Returns:
            Dict con la información procesada
        """
        try:
            notification_type = data.get('type')
            
            if notification_type == 'payment':
                payment_id = data['data']['id']
                payment_info = self.get_payment(payment_id)
                
                return {
                    'type': 'payment',
                    'data': payment_info
                }
            elif notification_type == 'merchant_order':
                order_id = data['data']['id']
                order_info = self.get_order(order_id)
                
                return {
                    'type': 'merchant_order',
                    'data': order_info
                }
            
            return {'type': 'unknown', 'data': data}
            
        except Exception as e:
            logger.error(f"Error al procesar webhook: {str(e)}")
            raise
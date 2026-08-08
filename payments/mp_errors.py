"""Map MercadoPago payment results to a user-facing message.

The Orders API (`/v1/orders`) returns the authoritative outcome at the payment level
(`transactions.payments[].status` / `status_detail`) with the order level as a roll-up.
A declined card still returns HTTP 201 — branch on the JSON, never the HTTP code.

Orders-API `status_detail` values mostly drop the legacy `cc_rejected_` prefix, but a few
keep it; we handle both forms. Messages are English source strings (Spanish lives in the
`.po`), shown to the buyer as a banner. There is no official verbatim message table for the
Orders API, so these are clear adaptations of each code's documented meaning.
"""
from django.utils.translation import gettext

# Outcome buckets derived from payment-level (preferred) / order-level status.
SUCCESS_STATUSES = {'processed', 'approved', 'accredited'}
REJECTED_STATUSES = {'rejected', 'failed', 'cancelled', 'canceled'}
# anything else (in_process, pending, action_required, processing, …) → pending


def _messages():
    bank_declined = gettext('Your bank declined the payment. Try another payment method or contact your bank.')
    check_card = gettext('Check your card details (number, expiration date and security code) and try again.')
    return {
        'accredited': gettext('Your payment was approved.'),
        # pending
        'pending': gettext('We are processing your payment. You can check the status in your Payment History.'),
        'pending_contingency': gettext('We are processing your payment. You can check the status in your Payment History.'),
        'pending_review_manual': gettext('Your payment is under review. You can check the status in your Payment History.'),
        'in_process': gettext('We are processing your payment. You can check the status in your Payment History.'),
        'in_review': gettext('Your payment is under review. You can check the status in your Payment History.'),
        # insufficient funds
        'insufficient_amount': gettext('Your card has insufficient funds. Try another card or payment method.'),
        'cc_rejected_insufficient_amount': gettext('Your card has insufficient funds. Try another card or payment method.'),
        'amount_limit_exceeded': gettext('The amount exceeds your card limit. Try another card or payment method.'),
        # bad card data
        'bad_filled_card_data': check_card,
        'invalid_card_token': gettext('There was a problem reading your card. Reload the page and try again.'),
        'cc_rejected_bad_filled_security_code': gettext('Check your card security code (CVV) and try again.'),
        'cc_rejected_bad_filled_date': gettext('Check your card expiration date and try again.'),
        'cc_rejected_bad_filled_card_number': gettext('Check your card number and try again.'),
        'cc_rejected_bad_filled_other': check_card,
        # call for authorize
        'required_call_for_authorize': gettext('You must authorize this payment with your bank. Call the number on the back of your card and try again.'),
        'cc_rejected_call_for_authorize': gettext('You must authorize this payment with your bank. Call the number on the back of your card and try again.'),
        # card disabled
        'card_disabled': gettext('Your card is not enabled for online purchases. Call your bank or use another card.'),
        'cc_rejected_card_disabled': gettext('Your card is not enabled for online purchases. Call your bank or use another card.'),
        # risk / issuer
        'high_risk': bank_declined,
        'rejected_by_issuer': bank_declined,
        'cc_rejected_high_risk': bank_declined,
        'cc_rejected_other_reason': bank_declined,
        # attempts / installments / duplicate
        'max_attempts_exceeded': gettext('You reached the maximum number of attempts. Try again later or use another payment method.'),
        'cc_rejected_max_attempts': gettext('You reached the maximum number of attempts. Try again later or use another payment method.'),
        'invalid_installments': gettext('The selected number of installments is not valid for this card.'),
        'cc_rejected_invalid_installments': gettext('The selected number of installments is not valid for this card.'),
        'duplicated_payment': gettext('You already made a payment for this amount. If you need to pay again, try later.'),
        'cc_rejected_duplicated_payment': gettext('You already made a payment for this amount. If you need to pay again, try later.'),
        # 3ds
        '3ds_challenge_expired': gettext('The card verification expired. Please try again.'),
        'processing_error': gettext('There was a processing error. Please try again in a few minutes.'),
    }


def generic_message():
    return gettext('The payment could not be processed. Try another card or payment method.')


def friendly_message(status_detail):
    """User-facing message for a MercadoPago status_detail (handles legacy prefix + fallback)."""
    if not status_detail:
        return generic_message()
    msgs = _messages()
    return (msgs.get(status_detail)
            or msgs.get('cc_rejected_' + status_detail)
            or msgs.get(status_detail.replace('cc_rejected_', ''))
            or generic_message())


def extract_payment_result(order_info):
    """Return (status, status_detail) preferring the payment level over the order roll-up."""
    status = order_info.get('status')
    status_detail = order_info.get('status_detail')
    payments = (order_info.get('transactions') or {}).get('payments') or []
    if payments:
        first = payments[0]
        status = first.get('status', status)
        status_detail = first.get('status_detail', status_detail)
    return status, status_detail


def classify(status):
    """Map a MercadoPago status to 'approved' | 'rejected' | 'pending'."""
    if status in SUCCESS_STATUSES:
        return 'approved'
    if status in REJECTED_STATUSES:
        return 'rejected'
    return 'pending'


# Order-level roll-up values that are NOT a specific rejection reason.
_GENERIC_DETAILS = {'failed', 'processed', 'pending', 'rejected', 'cancelled', 'canceled', ''}


def _scan(obj, key, out):
    """Recursively collect all string values stored under `key` anywhere in obj."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and isinstance(v, str):
                out.append(v)
            else:
                _scan(v, key, out)
    elif isinstance(obj, list):
        for item in obj:
            _scan(item, key, out)


def extract_error_detail(body):
    """Best-effort SPECIFIC reason/code from a MercadoPago error body.

    A declined card may come back as a 4xx (402/409/…) whose body carries the order; the
    real reason lives at the payment level (`transactions.payments[].status_detail`, e.g.
    `insufficient_amount`) while the order-level `status_detail` is just the generic
    `failed` roll-up. We scan the whole body recursively and prefer a specific reason over
    the roll-up, falling back to an `errors[].code`/`message` or any detail we found.
    """
    if not isinstance(body, (dict, list)):
        return None
    details = []
    _scan(body, 'status_detail', details)
    for d in details:                       # prefer a specific, non-roll-up reason
        if d and d not in _GENERIC_DETAILS:
            return d
    errors = body.get('errors') if isinstance(body, dict) else None
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        code = errors[0].get('code') or errors[0].get('message')
        if code:
            return code
    if isinstance(errors, dict):
        code = errors.get('code') or errors.get('message')
        if code:
            return code
    if details:                              # only the generic roll-up was present
        return details[0]
    if isinstance(body, dict):
        return body.get('status_detail') or body.get('error')
    return None

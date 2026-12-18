import hashlib
import ipaddress
import uuid
from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog
from .errors import APIError
from .security import hmac_key
import hmac

ERROR_MESSAGES = {
    "request_invalid": ("Request is invalid.", "İstek geçersiz."),
    "validation_error": ("Request is invalid.", "İstek geçersiz."),
    "origin_invalid": ("This request could not be validated.", "Bu istek doğrulanamadı."),
    "csrf_invalid": ("This request could not be validated. Refresh the page and try again.", "Bu istek doğrulanamadı. Sayfayı yenileyip tekrar deneyin."),
    "rate_limited": ("Too many requests. Try again later.", "Çok fazla istek gönderildi. Daha sonra tekrar deneyin."),
    "privacy_notice_invalid": ("The privacy notice changed. Review the current notice and try again.", "Gizlilik bildirimi değişti. Güncel bildirimi inceleyip tekrar deneyin."),
    "password_policy": ("Use a password with at least 12 characters that is not a common password.", "En az 12 karakterli ve yaygın olmayan bir parola kullanın."),
    "password_confirmation_mismatch": ("The passwords do not match.", "Parolalar eşleşmiyor."),
    "registration_received": ("If an account can be created for this address, a verification email will be sent.", "Bu adres için hesap oluşturulabiliyorsa doğrulama e-postası gönderilecektir."),
    "verification_invalid": ("The verification code is invalid or expired.", "Doğrulama kodu geçersiz veya süresi dolmuş."),
    "verification_complete": ("Your email address is verified.", "E-posta adresiniz doğrulandı."),
    "verification_resent": ("If the account is awaiting verification, a message will be sent when eligible.", "Hesap doğrulama bekliyorsa uygun olduğunda ileti gönderilecektir."),
    "login_invalid": ("Email address or password is incorrect.", "E-posta adresi veya parola hatalı."),
    "email_unverified": ("Verify your email address before signing in.", "Oturum açmadan önce e-posta adresinizi doğrulayın."),
    "account_unavailable": ("This account is unavailable.", "Bu hesap kullanılamıyor."),
    "authentication_required": ("Sign in to continue.", "Devam etmek için oturum açın."),
    "access_denied": ("You are not allowed to perform this action.", "Bu işlemi yapma izniniz yok."),
    "knowledge_hash_stale": ("The reviewed content has changed. Reload the item and review the current version.", "İncelenen içerik değişti. Öğeyi yenileyip güncel sürümü inceleyin."),
    "knowledge_version_not_reviewable": ("This document version is not available for review.", "Bu belge sürümü incelemeye açık değil."),
    "knowledge_pdf_mime_invalid": ("Upload a file with the application/pdf MIME type.", "application/pdf MIME türünde bir dosya yükleyin."),
    "knowledge_pdf_too_large": ("The PDF exceeds the configured upload size limit.", "PDF, yapılandırılmış yükleme boyutu sınırını aşıyor."),
    "knowledge_pdf_signature_invalid": ("The uploaded file does not have a valid PDF signature.", "Yüklenen dosyanın PDF imzası geçerli değil."),
    "knowledge_duplicate_source": ("A source with this SHA-256 hash is already registered.", "Bu SHA-256 özetine sahip kaynak zaten kayıtlı."),
    "knowledge_extraction_failed": ("The PDF could not be safely extracted. It remains quarantined.", "PDF güvenli biçimde çıkarılamadı. Karantinada kalmaya devam ediyor."),
    "knowledge_version_not_extractable": ("This quarantined version is not ready for extraction.", "Karantinadaki bu sürüm çıkarım için hazır değil."),
    "knowledge_source_integrity_failed": ("The stored PDF failed its integrity check.", "Saklanan PDF bütünlük denetimini geçemedi."),
    "knowledge_gates_incomplete": ("Required review and approval gates are not complete.", "Gerekli inceleme ve onay kapıları tamamlanmadı."),
    "resource_not_found": ("The requested resource was not found.", "İstenen kaynak bulunamadı."),
    "password_reset_received": ("If an active account matches this address, password reset instructions will be sent.", "Bu adres etkin bir hesapla eşleşiyorsa parola sıfırlama yönergeleri gönderilecektir."),
    "password_reset_invalid": ("The reset code is invalid or expired.", "Sıfırlama kodu geçersiz veya süresi dolmuş."),
    "password_reset_complete": ("Your password has been updated. Sign in with your new password.", "Parolanız güncellendi. Yeni parolanızla oturum açın."),
    "profile_updated": ("Your profile has been updated.", "Profiliniz güncellendi."),
    "logout_complete": ("You have signed out.", "Oturumunuz kapatıldı."),
    "sessions_revoked": ("All sessions have been signed out.", "Tüm oturumlar kapatıldı."),
    "privacy_request_received": ("Your request has been recorded.", "Talebiniz kaydedildi."),
    "notice_acknowledged": ("The notice acknowledgement has been recorded.", "Bildirim onayı kaydedildi."),
    "service_unavailable": ("The service is temporarily unavailable.", "Hizmet geçici olarak kullanılamıyor."),
}


def request_locale(request: Request) -> str:
    user_locale = getattr(request.state, "locale", None)
    if user_locale in {"en", "tr"}:
        return user_locale
    header = request.headers.get("x-user-locale", "")
    if header in {"en", "tr"}:
        return header
    return "tr" if request.headers.get("accept-language", "").lower().startswith("tr") else "en"


def error_text(code: str, locale: str) -> str:
    pair = ERROR_MESSAGES.get(code, ERROR_MESSAGES["request_invalid"])
    return pair[1 if locale == "tr" else 0]


def request_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    candidate = peer
    try:
        peer_address = ipaddress.ip_address(peer)
    except ValueError:
        return "unknown"

    trusted_networks = []
    for value in __import__("os").getenv("TRUSTED_PROXY_NETWORKS", "").split(","):
        try:
            trusted_networks.append(ipaddress.ip_network(value.strip(), strict=False))
        except ValueError:
            continue
    if any(peer_address in network for network in trusted_networks):
        forwarded = request.headers.get("x-forwarded-for", "")
        for value in reversed(forwarded.split(",")):
            try:
                address = ipaddress.ip_address(value.strip())
            except ValueError:
                continue
            candidate = address.compressed
            if not any(address in network for network in trusted_networks):
                break
    return candidate


def require_public_request(request: Request) -> None:
    origins = {value.strip().rstrip("/") for value in __import__("os").getenv("FRONTEND_ORIGINS", "http://localhost:3000").split(",") if value.strip()}
    origin = request.headers.get("origin", "").rstrip("/")
    if not origin or origin not in origins:
        raise APIError("origin_invalid", 403)
    if request.headers.get("x-requested-with", "").lower() != "fetch":
        raise APIError("csrf_invalid", 403)


def audit(db: Session, request: Request, *, actor_user_id: uuid.UUID | None, action: str, resource_type: str, resource_id: uuid.UUID | None = None, outcome: str = "success", metadata: dict | None = None) -> None:
    db.add(AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        occurred_at=datetime.now(timezone.utc),
        request_id=getattr(request.state, "request_id", None),
        outcome=outcome,
        metadata_json=metadata or {},
    ))


def fingerprint(value: str) -> str:
    return hmac.new(hmac_key(), value.encode("utf-8"), hashlib.sha256).hexdigest()

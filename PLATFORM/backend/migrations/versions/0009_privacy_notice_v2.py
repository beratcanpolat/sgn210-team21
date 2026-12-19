"""Publish prototype privacy notice proto-1 and retire local-Mailpit dev-1 notice."""
import hashlib
from alembic import op
import sqlalchemy as sa

revision = "0009_privacy_notice_v2"
down_revision = "0008_release_manifest"
branch_labels = depends_on = None

NOTICE_VERSION = "proto-1"
NOTICES = {
    "en": (
        "Prototype privacy notice (version proto-1). This educational prototype stores your account email, "
        "display name, password hash, verification state, session records and your acknowledgement. "
        "Do not enter real personal, confidential, or sensitive data, API keys, or passwords into fault "
        "descriptions. This informational notice is not legal advice and does not claim KVKK compliance. "
        "A legally reviewed notice and approved processing terms are required before real-user onboarding."
    ),
    "tr": (
        "Prototip gizlilik bildirimi (proto-1 sürümü). Bu eğitim prototipi hesap e-posta adresinizi, "
        "adınızı, parola özetinizi, doğrulama durumunuzu, oturum kayıtlarınızı ve bildirimi "
        "okuduğunuza ilişkin kaydı saklar. Arıza açıklamalarına gerçek kişisel, gizli veya hassas "
        "veriler, API anahtarları ya da parolalar girmeyin. Bu bilgilendirme hukuki danışmanlık "
        "değildir ve KVKK uyumluluğu iddiası taşımaz. Gerçek kullanıcılar alınmadan önce hukuken "
        "incelenmiş bir bildirim ve onaylanmış veri işleme koşulları gerekir."
    ),
}


def upgrade():
    op.execute(
        sa.text(
            "UPDATE privacy_notices SET retired_at = now() "
            "WHERE notice_type = 'account' AND version = 'dev-1' AND retired_at IS NULL"
        )
    )
    for locale, content in NOTICES.items():
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        uri = f"app://privacy-notices/{NOTICE_VERSION}/{locale}"
        op.execute(
            sa.text(
                "INSERT INTO privacy_notices (version, locale, notice_type, content_sha256, published_at, content_uri) "
                "VALUES (:version, :locale, 'account', :digest, now(), :uri) "
                "ON CONFLICT (notice_type, locale, version) DO NOTHING"
            ).bindparams(version=NOTICE_VERSION, locale=locale, digest=digest, uri=uri)
        )


def downgrade():
    op.execute(
        sa.text(
            "DELETE FROM privacy_notices WHERE notice_type = 'account' AND version = :version"
        ).bindparams(version=NOTICE_VERSION)
    )
    op.execute(
        sa.text(
            "UPDATE privacy_notices SET retired_at = NULL "
            "WHERE notice_type = 'account' AND version = 'dev-1'"
        )
    )

DEVELOPMENT_NOTICE_VERSION = "dev-1"
PROTO_NOTICE_VERSION = "proto-1"

DEVELOPMENT_NOTICES = {
    "en": (
        "Development privacy notice (version dev-1). This local prototype stores your account email, "
        "display name, password hash, verification state, session records and your acknowledgement. "
        "Verification and password-reset email messages are delivered to the local Mailpit inbox. "
        "Do not enter real personal data. This informational notice is not legal advice and does not "
        "claim KVKK compliance. A legally reviewed notice and approved processing terms are required "
        "before real-user onboarding."
    ),
    "tr": (
        "Geliştirme gizlilik bildirimi (dev-1 sürümü). Bu yerel prototip hesap e-posta adresinizi, "
        "adınızı, parola özetinizi, doğrulama durumunuzu, oturum kayıtlarınızı ve bildirimi "
        "okuduğunuza ilişkin kaydı saklar. Doğrulama ve parola sıfırlama e-postaları yerel Mailpit "
        "gelen kutusuna iletilir. Gerçek kişisel verileri girmeyin. Bu bilgilendirme hukuki danışmanlık "
        "değildir ve KVKK uyumluluğu iddiası taşımaz. Gerçek kullanıcılar alınmadan önce hukuken "
        "incelenmiş bir bildirim ve onaylanmış veri işleme koşulları gerekir."
    ),
}

PROTO_NOTICES = {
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

PRIVACY_NOTICES_BY_VERSION = {
    PROTO_NOTICE_VERSION: PROTO_NOTICES,
    DEVELOPMENT_NOTICE_VERSION: DEVELOPMENT_NOTICES,
}

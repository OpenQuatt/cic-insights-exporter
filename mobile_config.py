"""Public mobile client configuration from MIT-licensed home-assistant-quatt."""

# Remote API URLs (from kwatt)
FIREBASE_INSTALLATIONS_URL = (
    "https://firebaseinstallations.googleapis.com/v1/projects/"
    "quatt-production/installations"
)
FIREBASE_REMOTE_CONFIG_URL = (
    "https://firebaseremoteconfig.googleapis.com/v1/projects/"
    "1074628551428/namespaces/firebase:fetch"
)
FIREBASE_SIGNUP_URL = (
    "https://www.googleapis.com/identitytoolkit/v3/relyingparty/signupNewUser"
)
FIREBASE_ACCOUNT_INFO_URL = (
    "https://www.googleapis.com/identitytoolkit/v3/relyingparty/getAccountInfo"
)
FIREBASE_TOKEN_URL = "https://securetoken.googleapis.com/v1/token"
QUATT_API_BASE_URL = "https://mobile-api.quatt.io/api/v1"

# Firebase configuration (from kwatt)
GOOGLE_API_KEY = "AIzaSyDM4PIXYDS9x53WUj-tDjOVAb6xKgzxX9Y"
GOOGLE_APP_ID = "1:1074628551428:android:20ddeaf85c3cfec3336651"
GOOGLE_APP_INSTANCE_ID = "dwNCvvXLQrqvmUJlZajYzG"
GOOGLE_ANDROID_CERT = "1110A8F9B0DE16D417086A4BDBCF956070F0FD97"
GOOGLE_ANDROID_PACKAGE = "io.quatt.mobile.android"
GOOGLE_CLIENT_VERSION = "Android/Fallback/X24000001/FirebaseCore-Android"
GOOGLE_FIREBASE_CLIENT = (
    "H4sIAAAAAAAAAKtWykhNLCpJSk0sKVayio7VUSpLLSrOzM9TslIyUqoFAFyivEQfAAAA"
)

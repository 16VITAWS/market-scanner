/* Free private accounts (Firebase Authentication + Firestore). Paste the public web-app config from the Firebase console here.
   These values are NOT secrets (they only name your project); who can read what is decided by firestore.rules.
   While apiKey is empty, accounts are OFF and the portal opens as before. */
window.FIREBASE_CONFIG = {
  apiKey: "",
  authDomain: "",
  projectId: "",
  appId: ""
};

/* Optional owner approval. Set requireApproval to true and adminEmail to YOUR sign-in email: every new account then waits until you approve it in
   Safety & Compliance > Sessions. Also paste the same email into firestore.rules (ADMIN_EMAIL). Leave false to keep sign-up open as before. */
window.FIREBASE_CONFIG.requireApproval = false;
window.FIREBASE_CONFIG.adminEmail = "";

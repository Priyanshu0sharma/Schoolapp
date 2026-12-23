# CampusDesk for Android

This launcher opens the same HTTPS school application as a Trusted Web Activity. It does not embed credentials, use a separate student database, handle payments or add an ad SDK. Students can open public Study Material from the school chooser. All private workspace features still require a school-provisioned account.

## Build and Install

The package is `in.campusdesk.schoolapp`, target API 36, minimum Android API 26. Confirm the package and stable production domain before the first Play upload. Changing the package later means a new app listing. To use another production host, pass `-PcampusdeskHost=your.schoolapp.domain` and serve the association from that host.

Install JDK 17, Gradle 8.13, and Android SDK Platform 36 and Build Tools 35.0.0 through [Android Studio](https://developer.android.com/studio). Accept any SDK licenses in your own environment. From the repository root:

```powershell
gradle --project-dir android :app:assembleDebug :app:lintDebug :app:bundleRelease
```

The APK at `android/app/build/outputs/apk/debug/app-debug.apk` is for device testing, not Play upload. The `Android build` GitHub Actions workflow also builds both artifacts without release keys.

Version 1.0.1 corrects the launch URL's Android manifest type and uses Android Browser Helper's WebView fallback when no suitable TWA browser is available. An unverified but available browser can still show a Custom Tab. The debug APK is not the Play distribution: an installer, managed device or Play Protect can reject a sideloaded build, and signing keys can differ from an existing installation. Do not disable security protections. Share the web app or distribute a signed build from the Play Console test track.

For your first signed release, use Android Studio **Build > Generate Signed Bundle / APK > Android App Bundle** and create an upload key under your own control. Alternatively, set `CAMPUSDESK_KEYSTORE` (absolute file path), `CAMPUSDESK_KEY_ALIAS`, `CAMPUSDESK_STORE_PASSWORD` and `CAMPUSDESK_KEY_PASSWORD` in your terminal and run `gradle --project-dir android :app:bundleRelease`. Never commit the key or passwords. Increment `versionCode` for later uploads.

## Play Console Checklist

1. Upload the signed `app-release.aab` to **Internal testing** with Play App Signing. Do not upload the unsigned CI artifact as-is.
2. In Play Console, open **App integrity → App signing** and copy SHA-256 from the **app signing key certificate**, not the upload key certificate. In Vercel Production, set `CAMPUSDESK_ANDROID_FINGERPRINTS` to that value and redeploy. Verify `/.well-known/assetlinks.json` returns your package and fingerprint. Chrome uses this association for fullscreen mode. For local testing before Play, Chrome may show its address bar unless the website also lists the APK's signing fingerprint. Never publish a CI debug fingerprint on production.
3. Set `CAMPUSDESK_SUPPORT_EMAIL` to the monitored support inbox, confirm the operator name and privacy, retention and deletion details, and use [the app privacy page](https://schoolapp-dusky.vercel.app/privacy) in the listing. Provide accurate Data safety, target audience and content rating declarations. Children can access Study Material; review [Families requirements](https://support.google.com/googleplay/android-developer/answer/9893335) and [content moderation requirements](https://support.google.com/googleplay/android-developer/answer/9876937) before submitting. Staff need an operational process for reviewing reports and handling deletion requests.
4. In **App access**, give reviewers the school code, reusable credentials and steps for each restricted workflow. Use a separate workspace with fictional records and no access to real schools. The existing `demo` is read-only on Vercel; it is not enough to review writing and publishing.
5. Install the build from Play on a real Android device. Verify the school chooser, staff/parent login, Android back navigation, class filters, PDF download, reporting, offline screen and fullscreen association. Capture store screenshots with fictional data. Where applicable, satisfy [closed testing requirements](https://support.google.com/googleplay/android-developer/answer/14151465) before production.

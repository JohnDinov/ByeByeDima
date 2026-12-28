import java.io.FileInputStream
import java.util.Properties
import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

val keystoreProps = Properties().apply {
    val f = rootProject.file("keystore.properties")
    if (f.exists()) FileInputStream(f).use { load(it) }
}

// --- Update / release configuration (overridable via -P or environment) ------
val repoSpec = (project.findProperty("updateRepo") as String?)
    ?: System.getenv("BYEBYEDIMA_REPO")
    ?: "OWNER/ByeByeDima"
val repoParts = repoSpec.split("/", limit = 2)
val repoOwner = repoParts.getOrElse(0) { "OWNER" }.trim()
val repoName = repoParts.getOrElse(1) { "ByeByeDima" }.trim()
val updateApiBase = ((project.findProperty("updateApiBase") as String?)
    ?: System.getenv("BYEBYEDIMA_UPDATE_API_BASE")
    ?: "https://api.github.com").trimEnd('/')

val publicKeyPemFile = rootProject.file("../keys/update_signing_public.pem")
val updatePublicKeyB64 = (project.findProperty("updatePublicKeyB64") as String?)
    ?: System.getenv("BYEBYEDIMA_UPDATE_PUBLIC_KEY")
    ?: (if (publicKeyPemFile.exists()) {
        publicKeyPemFile.readText().lines().filter { it.isNotBlank() && !it.startsWith("-----") }.joinToString("")
    } else "")

val linkSecretFile = rootProject.file("../keys/link_secret.txt")
val linkSecretB64 = ((project.findProperty("linkSecretB64") as String?)
    ?: System.getenv("BYEBYEDIMA_LINK_SECRET_B64")
    ?: (if (linkSecretFile.exists()) linkSecretFile.readText().trim() else ""))
if (linkSecretB64.isEmpty()) {
    throw GradleException("Device-link secret is missing: create keys/link_secret.txt (python tools/gen_update_keys.py --ensure-link) or pass -PlinkSecretB64=...")
}

val appVersionName = (project.findProperty("appVersionName") as String?)
    ?: System.getenv("BYEBYEDIMA_MOBILE_VERSION")
    ?: "2.1.0"

fun semverToCode(v: String): Int {
    val m = Regex("^(\\d+)\\.(\\d+)\\.(\\d+)").find(v) ?: return 1
    val (maj, min, pat) = m.destructured
    return maj.toInt() * 10000 + min.toInt() * 100 + pat.toInt()
}
val computedVersionCode = (project.findProperty("appVersionCode") as String?)?.toInt()
    ?: (System.getenv("BYEBYEDIMA_MOBILE_VERSION_CODE")?.toIntOrNull())
    ?: semverToCode(appVersionName)

android {
    namespace = "com.byebyedima.mobile"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.byebyedima.mobile"
        minSdk = 26
        targetSdk = 36
        versionCode = computedVersionCode
        versionName = appVersionName

        buildConfigField("String", "UPDATE_REPO_OWNER", "\"$repoOwner\"")
        buildConfigField("String", "UPDATE_REPO_NAME", "\"$repoName\"")
        buildConfigField("String", "UPDATE_API_BASE", "\"$updateApiBase\"")
        buildConfigField("String", "UPDATE_PUBLIC_KEY_B64", "\"$updatePublicKeyB64\"")
        buildConfigField("String", "LINK_SECRET_B64", "\"$linkSecretB64\"")
    }

    signingConfigs {
        create("release") {
            if (keystoreProps.isNotEmpty()) {
                storeFile = rootProject.file(keystoreProps.getProperty("storeFile"))
                storePassword = keystoreProps.getProperty("storePassword")
                keyAlias = keystoreProps.getProperty("keyAlias")
                keyPassword = keystoreProps.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
        }
        release {
            isMinifyEnabled = false
            isShrinkResources = false
            signingConfig = if (keystoreProps.isNotEmpty()) {
                signingConfigs.getByName("release")
            } else {
                signingConfigs.getByName("debug")
            }
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    lint {
        checkReleaseBuilds = false
        abortOnError = false
    }

    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2025.06.01")
    implementation(composeBom)

    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")

    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")

    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")

    debugImplementation("androidx.compose.ui:ui-tooling")
    testImplementation("junit:junit:4.13.2")
}

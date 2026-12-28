package com.byebyedima.mobile.data

import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

fun certFingerprintHex(cert: X509Certificate): String {
    val digest = MessageDigest.getInstance("SHA-256").digest(cert.encoded)
    return digest.joinToString("") { "%02x".format(it) }
}

/**
 * Trust manager that pins the PC's self-signed TLS certificate by its SHA-256
 * fingerprint. If [expectedFingerprint] is null (only used during the initial
 * pairing handshake), any certificate is accepted and the caller must pin the
 * certificate it actually saw after the request completes.
 */
class PinnedTrustManager(private val expectedFingerprint: String?) : X509TrustManager {
    /** Fingerprint of the last server certificate seen during a TLS handshake. */
    @Volatile
    var lastSeenFingerprint: String? = null
        private set

    override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        throw CertificateException("Client certificates are not used")
    }

    override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        val leaf = chain?.firstOrNull() ?: throw CertificateException("Empty certificate chain")
        val actual = certFingerprintHex(leaf)
        if (expectedFingerprint != null && !actual.equals(expectedFingerprint, ignoreCase = true)) {
            throw CertificateException("TLS certificate fingerprint mismatch")
        }
        lastSeenFingerprint = actual
    }

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}

fun buildPinnedSocketFactory(fingerprint: String?): Pair<SSLSocketFactory, X509TrustManager> {
    val manager = PinnedTrustManager(fingerprint)
    val context = SSLContext.getInstance("TLS")
    context.init(null, arrayOf<TrustManager>(manager), SecureRandom())
    return Pair(context.socketFactory, manager)
}

fun buildPinnedClient(
    fingerprint: String?,
    connectTimeoutSec: Long = 4,
    readTimeoutSec: Long = 12,
    writeTimeoutSec: Long = 12,
): OkHttpClient = buildPinnedClientWithManager(fingerprint, connectTimeoutSec, readTimeoutSec, writeTimeoutSec).first

fun buildPinnedClientWithManager(
    fingerprint: String?,
    connectTimeoutSec: Long = 4,
    readTimeoutSec: Long = 12,
    writeTimeoutSec: Long = 12,
): Pair<OkHttpClient, PinnedTrustManager> {
    val (factory, manager) = buildPinnedSocketFactory(fingerprint)
    val client = OkHttpClient.Builder()
        .sslSocketFactory(factory, manager)
        // Identity is verified by certificate fingerprint pinning instead of CN/SAN.
        .hostnameVerifier { _, _ -> true }
        .connectTimeout(connectTimeoutSec, TimeUnit.SECONDS)
        .readTimeout(readTimeoutSec, TimeUnit.SECONDS)
        .writeTimeout(writeTimeoutSec, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()
    return Pair(client, manager as PinnedTrustManager)
}

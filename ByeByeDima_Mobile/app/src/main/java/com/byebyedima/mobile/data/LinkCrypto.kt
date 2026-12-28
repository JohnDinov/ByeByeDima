package com.byebyedima.mobile.data

import android.util.Base64
import com.byebyedima.mobile.BuildConfig
import java.security.MessageDigest
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Shared device-link secret (build-time PSK) used for automatic, zero-confirmation
 * pairing. Both the PC service and this app are built with the same key.
 */
object LinkCrypto {
    private val keyBytes: ByteArray by lazy {
        Base64.decode(BuildConfig.LINK_SECRET_B64, Base64.DEFAULT)
    }

    fun hmacSha256Hex(message: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(keyBytes, "HmacSHA256"))
        val digest = mac.doFinal(message.toByteArray(Charsets.UTF_8))
        return digest.joinToString("") { "%02x".format(it) }
    }

    fun constantTimeEquals(a: String, b: String): Boolean {
        val x = a.toByteArray(Charsets.UTF_8)
        val y = b.toByteArray(Charsets.UTF_8)
        return MessageDigest.isEqual(x, y)
    }

    fun pingProof(nonce: String, tlsFp: String, pcId: String): String =
        hmacSha256Hex("bbd-ping-v2|$nonce|${tlsFp.lowercase()}|$pcId")

    fun pairProof(deviceId: String, pcId: String, tlsFp: String, nonce: String): String =
        hmacSha256Hex("bbd-pair-v2|$deviceId|$pcId|${tlsFp.lowercase()}|$nonce")
}

package com.byebyedima.mobile.data

import android.os.SystemClock
import com.byebyedima.mobile.BuildConfig
import com.byebyedima.mobile.core.DiscoveredPc
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.SocketTimeoutException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * Finds System32_cmd instances on the local Wi-Fi network via UDP broadcast.
 * PC listens on UDP 47821 and answers with a unicast offer containing its API
 * port, TLS fingerprint and version.
 */
class DiscoveryClient {

    suspend fun discover(timeoutMs: Long = 2600): List<DiscoveredPc> = withContext(Dispatchers.IO) {
        val socket = DatagramSocket(null)
        try {
            socket.reuseAddress = true
            socket.broadcast = true
            socket.bind(InetSocketAddress(0))
            socket.soTimeout = 250

            val nonce = java.util.UUID.randomUUID().toString().replace("-", "")
            val payload = JSONObject()
                .put("app", "bye_bye_dima")
                .put("type", "discover")
                .put("v", 1)
                .put("nonce", nonce)
                .toString()
                .toByteArray(Charsets.UTF_8)

            val targets = LinkedHashSet<InetAddress>()
            runCatching { targets.add(InetAddress.getByName("255.255.255.255")) }
            runCatching {
                val interfaces = NetworkInterface.getNetworkInterfaces()?.toList().orEmpty()
                for (nif in interfaces) {
                    if (!nif.isUp || nif.isLoopback) continue
                    for (ia in nif.interfaceAddresses) {
                        ia.broadcast?.let { targets.add(it) }
                    }
                }
            }
            // Dev/test builds can also reach System32_cmd running on the emulator host.
            if (BuildConfig.DEBUG) {
                runCatching { targets.add(InetAddress.getByName("10.0.2.2")) }
            }
            for (addr in targets) {
                runCatching { socket.send(DatagramPacket(payload, payload.size, addr, DISCOVERY_PORT)) }
            }

            val found = LinkedHashMap<String, DiscoveredPc>()
            val deadline = SystemClock.elapsedRealtime() + timeoutMs
            val buffer = ByteArray(4096)
            while (SystemClock.elapsedRealtime() < deadline) {
                val packet = DatagramPacket(buffer, buffer.size)
                try {
                    socket.receive(packet)
                } catch (e: SocketTimeoutException) {
                    continue
                } catch (e: Exception) {
                    break
                }
                val text = String(packet.data, packet.offset, packet.length, Charsets.UTF_8)
                val obj = runCatching { JSONObject(text) }.getOrNull() ?: continue
                if (obj.optString("app") != "bye_bye_dima") continue
                if (obj.optString("type") != "offer") continue
                if (obj.optString("nonce") != nonce) continue
                if (obj.optInt("v", 0) != 1) continue
                val pcId = obj.optString("pc_id")
                val port = obj.optInt("port", 0)
                val tlsFp = obj.optString("tls_fp")
                if (pcId.isBlank() || port !in 1..65535 || tlsFp.length != 64) continue
                val host = packet.address?.hostAddress ?: continue
                if (found.containsKey(pcId)) continue
                found[pcId] = DiscoveredPc(
                    pcId = pcId,
                    name = obj.optString("name", "Компьютер").ifBlank { "Компьютер" },
                    host = host,
                    port = port,
                    tlsFp = tlsFp,
                    version = obj.optString("version", ""),
                )
            }
            found.values.toList()
        } finally {
            runCatching { socket.close() }
        }
    }

    companion object {
        const val DISCOVERY_PORT = 47821
    }
}

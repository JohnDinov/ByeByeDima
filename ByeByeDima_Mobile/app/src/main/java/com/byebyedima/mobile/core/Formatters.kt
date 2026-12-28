package com.byebyedima.mobile.core

import java.util.Locale

fun formatHms(totalSeconds: Long): String {
    val s = totalSeconds.coerceAtLeast(0)
    val h = s / 3600
    val m = (s % 3600) / 60
    val sec = s % 60
    return String.format(Locale.US, "%02d:%02d:%02d", h, m, sec)
}

fun formatShortDuration(totalSeconds: Long): String {
    val s = totalSeconds.coerceAtLeast(0)
    val h = s / 3600
    val m = (s % 3600) / 60
    val sec = s % 60
    return buildString {
        if (h > 0) append("$h ч ")
        if (m > 0 || h > 0) append("$m мин")
        if (sec > 0 && h == 0L) {
            if (isNotEmpty()) append(" ")
            append("$sec сек")
        }
    }.trim().ifEmpty { "0 сек" }
}

fun formatCompactDuration(totalSeconds: Long): String {
    val s = totalSeconds.coerceAtLeast(0)
    if (s < 60) return "$s сек"
    val h = s / 3600
    val m = (s % 3600) / 60
    return if (h > 0) "${h} ч ${m} мин" else "${m} мин"
}

fun formatClockTime(epochMs: Long): String {
    return java.text.SimpleDateFormat("HH:mm", Locale.getDefault()).format(java.util.Date(epochMs))
}

fun formatDateTime(epochMs: Long): String {
    return java.text.SimpleDateFormat("dd.MM, HH:mm", Locale.getDefault()).format(java.util.Date(epochMs))
}

fun formatChatTime(epochSec: Double): String {
    return java.text.SimpleDateFormat("HH:mm", Locale.getDefault()).format(java.util.Date((epochSec * 1000).toLong()))
}

/** Human TTL for chat messages: "45 сек", "2 мин", "1 ч 30 мин", "24 ч". */
fun formatTtl(ttlSec: Double): String {
    val total = ttlSec.toLong().coerceAtLeast(0)
    val h = total / 3600
    val m = (total % 3600) / 60
    val s = total % 60
    return when {
        h > 0 && m > 0 -> "$h ч $m мин"
        h > 0 -> "$h ч"
        m > 0 && s > 0 && m < 10 -> "$m мин $s сек"
        m > 0 -> "$m мин"
        else -> "$s сек"
    }
}

/** Compact live countdown: "0:42", "12:05", "1:02:09". */
fun formatCountdownShort(totalSeconds: Long): String {
    val s = totalSeconds.coerceAtLeast(0)
    val h = s / 3600
    val m = (s % 3600) / 60
    val sec = s % 60
    return if (h > 0) String.format(Locale.US, "%d:%02d:%02d", h, m, sec) else String.format(Locale.US, "%d:%02d", m, sec)
}

/** Compact plan duration without zero parts: "8 ч", "30 мин", "45 сек". */
fun formatPlanDuration(totalSeconds: Long): String {
    val s = totalSeconds.coerceAtLeast(0)
    val h = s / 3600
    val m = (s % 3600) / 60
    val sec = s % 60
    val parts = ArrayList<String>(3)
    if (h > 0) parts.add("$h ч")
    if (m > 0) parts.add("$m мин")
    if (sec > 0) parts.add("$sec сек")
    return parts.joinToString(" ").ifEmpty { "0 сек" }
}

fun greetingForHour(hour: Int): String = when (hour) {
    in 5..11 -> "Доброе утро."
    in 12..17 -> "Добрый день."
    in 18..22 -> "Добрый вечер."
    else -> "Доброй ночи."
}

fun friendlyBrowser(exe: String?): String {
    return when (exe?.lowercase(Locale.US)) {
        null, "" -> "браузер"
        "chrome.exe" -> "Google Chrome"
        "msedge.exe" -> "Microsoft Edge"
        "firefox.exe" -> "Firefox"
        "brave.exe" -> "Brave"
        "opera.exe" -> "Opera"
        "vivaldi.exe" -> "Vivaldi"
        "yandex.exe", "browser.exe" -> "Яндекс Браузер"
        "comet.exe" -> "Comet"
        "chromium.exe" -> "Chromium"
        else -> exe
    }
}

fun shortFpFromHex(fpHex: String): String {
    val clean = fpHex.filter { it.isLetterOrDigit() }.uppercase(Locale.US)
    val head = clean.take(8)
    return if (head.length >= 8) head.substring(0, 4) + "-" + head.substring(4, 8) else head
}

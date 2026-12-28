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

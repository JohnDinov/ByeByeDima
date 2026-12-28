package com.byebyedima.mobile.core

/** Minimal SemVer parser/comparator mirroring the PC side. */
data class SemVer(val major: Int, val minor: Int, val patch: Int, val preRelease: String) : Comparable<SemVer> {
    override fun compareTo(other: SemVer): Int {
        if (major != other.major) return major.compareTo(other.major)
        if (minor != other.minor) return minor.compareTo(other.minor)
        if (patch != other.patch) return patch.compareTo(other.patch)
        val a = preRelease.isEmpty()
        val b = other.preRelease.isEmpty()
        if (a && b) return 0
        if (a) return 1
        if (b) return -1
        return preRelease.compareTo(other.preRelease)
    }
}

private val SEMVER_RE = Regex("^v?(\\d+)\\.(\\d+)\\.(\\d+)(?:[-+]([0-9A-Za-z.\\-]+))?$")

fun parseSemVer(value: String): SemVer? {
    val m = SEMVER_RE.matchEntire(value.trim()) ?: return null
    val (major, minor, patch) = m.destructured
    return SemVer(major.toInt(), minor.toInt(), patch.toInt(), m.groupValues.getOrElse(4) { "" })
}

fun isNewerVersion(candidate: String, current: String): Boolean {
    val c = parseSemVer(candidate) ?: return false
    val b = parseSemVer(current) ?: return false
    return c > b
}

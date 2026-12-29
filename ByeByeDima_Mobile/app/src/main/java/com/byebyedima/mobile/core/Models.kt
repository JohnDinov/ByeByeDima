package com.byebyedima.mobile.core

/** Data models shared between the network layer, domain and UI (API v2). */

data class Pairing(
    val pcId: String,
    val host: String,
    val port: Int,
    val token: String,
    val tlsFp: String,
    val pcName: String,
    val pcVersion: String,
)

data class PcInfo(
    val pcName: String,
    val pcVersion: String,
    val pcId: String,
    val apiVersion: Int = 2,
    val locked: Boolean,
    val frozenCount: Int,
    val playActive: Boolean,
    val lockState: String = "idle",
    val tlsFpShort: String? = null,
)

data class AppInfo(
    val id: String,
    val name: String,
    val exe: String,
    val iconBase64: String?,
    val pids: List<Int>,
    val frozen: Boolean,
    val status: String,          // active | frozen | unfreezing | error
    val title: String,
    val frozenAppId: String?,
    val error: String? = null,
    val rejectedLaunches: Int = 0,
)

data class PlayResult(
    val playing: Boolean,
    val app: String,
    val exe: String,
    val method: String,
    val foreground: Boolean,
    val minimized: Int,
    val totalMinimized: Int,
    val mode: String = "launch",       // launch | place | account_place
    val username: String? = null,
    val placeId: Long? = null,
    val placeName: String? = null,
)

data class RobloxProfile(
    val username: String = "",
    val place: String = "",
)

data class ScreamerInfo(
    val id: String,
    val name: String,
    val durationSec: Double = 3.5,
    val source: String = "generated",
)

data class ScreamerTriggerResult(
    val id: String,
    val name: String,
    val durationSec: Double,
    val startedAt: Double,
)

data class RestoreResult(
    val restored: Int,
    val playing: Boolean,
)

data class LockState(
    val state: String,            // idle | scheduled | locked | finished | cancelled
    val scheduleId: String?,
    val startAt: Double?,
    val endAt: Double?,
    val untilStartSec: Double?,
    val remainingSec: Double?,
    val locked: Boolean,
    val pinLen: Int?,
    val reason: String?,
    val serverTime: Double,
    val messageTtlSec: Double = 120.0,
)

data class PcState(
    val pcVersion: String,
    val locked: Boolean,
    val workstationLocked: Boolean,
    val frozen: List<String>,
    val playActive: Boolean,
    val lock: LockState?,
    val serverTime: Double = 0.0,
    val playExe: String? = null,
    val playMinimized: Int = 0,
    val playMode: String = "launch",
    val playUsername: String? = null,
    val playPlaceId: Long? = null,
    val playPlaceName: String? = null,
)

data class ChatMessage(
    val id: String,
    val text: String,
    val createdAt: Double,
    val deliveredAt: Double?,
    val shownAt: Double?,
    val status: String,           // delivered | shown
    val ttlSec: Double = 120.0,
    val kind: String = "text",    // text | sticker | photo
    val sticker: String? = null,
    val textScale: Double = 1.0,
    val hasImage: Boolean = false,
    val imageUrl: String? = null,
)

data class ChatSettings(
    val ttlSec: Double = 120.0,
    val ttlMin: Double = 5.0,
    val ttlMax: Double = 86400.0,
    val textScaleMin: Double = 0.6,
    val textScaleMax: Double = 1.8,
    val stickers: List<String> = emptyList(),
)

data class PcUpdateCheck(
    val configured: Boolean,
    val available: Boolean,
    val currentVersion: String,
    val latestVersion: String?,
    val notes: String?,
    val size: Long?,
    val releaseTag: String?,
    val reason: String?,
)

data class PcUpdateJob(
    val state: String,
    val progress: Int,
    val version: String?,
    val error: String?,
    val code: String?,
)

data class MobileUpdateInfo(
    val version: String,
    val tag: String,
    val notes: String,
    val size: Long,
    val assetName: String,
    val assetUrl: String,
    val sha256: String,
    val sig: String,
    val publishedAt: String,
)

data class DiscoveredPc(
    val pcId: String,
    val name: String,
    val host: String,
    val port: Int,
    val tlsFp: String,
    val version: String,
    val autoPair: Boolean = true,
)

data class PairOutcome(
    val token: String,
    val deviceId: String,
    val pcName: String,
    val pcVersion: String,
    val pcId: String,
    val tlsFp: String,
)

// ---------------------------------------------------------------------------
// Screen time
// ---------------------------------------------------------------------------

data class TopApp(
    val id: String,
    val name: String,
    val seconds: Long,
    val iconBase64: String?,
)

data class ScreenTimeSummary(
    val totalSeconds: Long,
    val activeSeconds: Long,
    val idleSeconds: Long,
    val appSeconds: Long,
    val launches: Int,
    val topApp: TopApp?,
    val avgPerDaySeconds: Long,
    val changePercent: Double?,
    val prevTotalSeconds: Long?,
    val days: Int,
)

data class AppUsage(
    val id: String,
    val name: String,
    val exe: String,
    val iconBase64: String?,
    val seconds: Long,
    val percent: Double,
    val launches: Int,
)

data class ChartPoint(
    val key: String,
    val label: String,
    val start: Double,
    val end: Double,
    val totalSeconds: Long,
    val activeSeconds: Long,
    val idleSeconds: Long,
    val appSeconds: Long,
    val current: Boolean,
)

data class ScreenTimeCharts(
    val granularity: String,
    val series: List<ChartPoint>,
    val weekly: List<ChartPoint>,
    val monthly: List<ChartPoint>,
    val yearly: List<ChartPoint>,
)

data class ScreenTimeReport(
    val period: String,
    val from: Double,
    val to: Double,
    val serverTime: Double,
    val summary: ScreenTimeSummary,
    val apps: List<AppUsage>,
    val charts: ScreenTimeCharts,
)

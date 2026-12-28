package com.byebyedima.mobile.data

import android.content.Context
import com.byebyedima.mobile.domain.ConnectionManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow

/** Debug-only preset used to automate Sleep screen checks (ignored in release builds). */
data class SleepDebugPreset(
    val startDelaySec: Long,
    val durationSec: Long,
    val pin: String?,
)

/** Manual dependency graph, created once in [com.byebyedima.mobile.ByeByeDimaApp]. */
class AppGraph(context: Context) {
    val appContext: Context = context.applicationContext
    val scope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    val settings: SettingsStore = SettingsStore(appContext)
    val discovery: DiscoveryClient = DiscoveryClient()
    val connection: ConnectionManager = ConnectionManager(appContext, settings, scope)
    val updates: UpdateRepository = UpdateRepository(appContext)

    private val _navigation = MutableSharedFlow<String>(extraBufferCapacity = 4, onBufferOverflow = BufferOverflow.DROP_OLDEST)
    val navigation: SharedFlow<String> = _navigation.asSharedFlow()

    @Volatile
    private var pendingNavigation: String? = null

    @Volatile
    private var pendingSleepPreset: SleepDebugPreset? = null

    fun requestNavigation(target: String) {
        pendingNavigation = target
        _navigation.tryEmit(target)
    }

    fun consumePendingNavigation(): String? {
        val value = pendingNavigation
        pendingNavigation = null
        return value
    }

    fun setDebugSleepPreset(preset: SleepDebugPreset?) {
        if (com.byebyedima.mobile.BuildConfig.DEBUG) pendingSleepPreset = preset
    }

    fun consumeSleepPreset(): SleepDebugPreset? {
        val value = pendingSleepPreset
        pendingSleepPreset = null
        return value
    }
}

package com.byebyedima.mobile

import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.byebyedima.mobile.data.AppGraph
import com.byebyedima.mobile.data.SleepDebugPreset
import com.byebyedima.mobile.ui.ByeByeDimaRoot
import com.byebyedima.mobile.ui.theme.ByeByeDimaTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        val graph = (application as ByeByeDimaApp).graph
        handleIntent(intent, graph)
        setContent {
            ByeByeDimaTheme {
                ByeByeDimaRoot(graph)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent, (application as ByeByeDimaApp).graph)
    }

    private fun handleIntent(intent: Intent?, graph: AppGraph) {
        if (intent == null || !BuildConfig.DEBUG) return
        // Debug-only automation hook: preselect the Sleep schedule from an adb intent.
        if (intent.hasExtra(EXTRA_DEBUG_SLEEP_START) && intent.hasExtra(EXTRA_DEBUG_SLEEP_DURATION)) {
            // Accept both `--ei` (Int) and `--el` (Long) extras.
            val start = numericExtra(intent, EXTRA_DEBUG_SLEEP_START)
            val duration = numericExtra(intent, EXTRA_DEBUG_SLEEP_DURATION)
            val pin = intent.getStringExtra(EXTRA_DEBUG_SLEEP_PIN)
            intent.removeExtra(EXTRA_DEBUG_SLEEP_START)
            intent.removeExtra(EXTRA_DEBUG_SLEEP_DURATION)
            intent.removeExtra(EXTRA_DEBUG_SLEEP_PIN)
            if (start >= 0 && duration > 0) {
                graph.setDebugSleepPreset(SleepDebugPreset(start, duration, pin))
                graph.requestNavigation("sleep")
            }
        }
    }

    private fun numericExtra(intent: Intent, key: String): Long {
        val value = intent.extras?.get(key) ?: return -1L
        return when (value) {
            is Number -> value.toLong()
            is String -> value.toLongOrNull() ?: -1L
            else -> -1L
        }
    }

    companion object {
        const val EXTRA_DEBUG_SLEEP_START = "sleep_start_sec"
        const val EXTRA_DEBUG_SLEEP_DURATION = "sleep_duration_sec"
        const val EXTRA_DEBUG_SLEEP_PIN = "sleep_pin"
    }
}

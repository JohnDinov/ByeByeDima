package com.byebyedima.mobile.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.byebyedima.mobile.data.AppGraph
import com.byebyedima.mobile.data.SleepDebugPreset
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.screens.ChatScreen
import com.byebyedima.mobile.ui.screens.ConnectSheetContent
import com.byebyedima.mobile.ui.screens.FreezeScreen
import com.byebyedima.mobile.ui.screens.HomeScreen
import com.byebyedima.mobile.ui.screens.PlayScreen
import com.byebyedima.mobile.ui.screens.ScreamerScreen
import com.byebyedima.mobile.ui.screens.ScreenTimeScreen
import com.byebyedima.mobile.ui.screens.SleepScreen
import com.byebyedima.mobile.ui.screens.UpdateScreen
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlinx.coroutines.launch

private enum class Screen(val depth: Int) {
    Home(0),
    Sleep(1),
    Freeze(1),
    Play(1),
    Screamer(1),
    ScreenTime(1),
    Chat(1),
    Update(1),
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ByeByeDimaRoot(graph: AppGraph, vm: AppViewModel = viewModel()) {
    val connState by vm.connState.collectAsStateWithLifecycle()
    val updateBadge by vm.updateBadge.collectAsStateWithLifecycle()
    val sheetVisible by vm.connectSheetVisible.collectAsStateWithLifecycle()
    val pairing by vm.pairing.collectAsStateWithLifecycle()
    val discovery by vm.discovery.collectAsStateWithLifecycle()
    val playState by vm.playState.collectAsStateWithLifecycle()
    val playProfile by vm.playProfile.collectAsStateWithLifecycle()
    val todayScreenTime by vm.todayScreenTime.collectAsStateWithLifecycle()
    val lastChatPreview by vm.lastChatText.collectAsStateWithLifecycle()

    var screen by rememberSaveable { mutableStateOf(Screen.Home) }
    var sleepPreset by remember { mutableStateOf<SleepDebugPreset?>(null) }
    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()

    // Navigation requests (deep links, debug intents).
    LaunchedEffect(Unit) {
        graph.consumePendingNavigation()?.let { target ->
            if (target == "sleep") {
                sleepPreset = graph.consumeSleepPreset()
                screen = Screen.Sleep
            }
        }
        graph.navigation.collect { target ->
            if (target == "sleep") {
                sleepPreset = graph.consumeSleepPreset()
                screen = Screen.Sleep
            }
        }
    }

    // Global one-off messages.
    LaunchedEffect(Unit) {
        vm.messages.collect { msg ->
            snackbarHostState.currentSnackbarData?.dismiss()
            scope.launch { snackbarHostState.showSnackbar(msg, duration = SnackbarDuration.Short) }
        }
    }

    // Refresh lightweight home data whenever we are on the home screen.
    LaunchedEffect(screen, connState.status) {
        if (screen == Screen.Home) {
            vm.refreshHomeData()
        }
    }

    BackHandler(enabled = screen != Screen.Home) {
        screen = Screen.Home
    }

    Box(modifier = Modifier.fillMaxSize().background(BbdColors.Bg)) {
        AnimatedContent(
            targetState = screen,
            transitionSpec = {
                val enterSpring = spring<Float>(dampingRatio = 0.88f, stiffness = 360f)
                if (targetState.depth > initialState.depth) {
                    (slideInHorizontally(spring(dampingRatio = 0.9f, stiffness = 320f)) { full -> full / 3 } +
                        fadeIn(tween(260)) + scaleIn(enterSpring, initialScale = 0.965f)) togetherWith
                        (slideOutHorizontally(tween(280)) { full -> -full / 7 } +
                            fadeOut(tween(180)) + scaleOut(tween(220), targetScale = 0.985f))
                } else if (targetState.depth < initialState.depth) {
                    (slideInHorizontally(tween(320)) { full -> -full / 4 } +
                        fadeIn(tween(220)) + scaleIn(enterSpring, initialScale = 0.965f)) togetherWith
                        (slideOutHorizontally(tween(320)) { full -> full / 4 } +
                            fadeOut(tween(200)) + scaleOut(tween(240), targetScale = 1.02f))
                } else {
                    (slideInHorizontally(tween(340)) { full -> full / 4 } + fadeIn(tween(260))) togetherWith
                        (slideOutHorizontally(tween(260)) { full -> -full / 8 } + fadeOut(tween(180)))
                }
            },
            label = "screen-transition",
        ) { target ->
            when (target) {
                Screen.Home -> HomeScreen(
                    connState = connState,
                    updateBadge = updateBadge,
                    todayScreenTime = todayScreenTime,
                    lastChatText = lastChatPreview,
                    onOpenConnect = vm::openConnectSheet,
                    onOpenSleep = {
                        sleepPreset = graph.consumeSleepPreset()
                        screen = Screen.Sleep
                    },
                    onOpenFreeze = { screen = Screen.Freeze },
                    onPlay = { screen = Screen.Play },
                    onOpenScreamer = { screen = Screen.Screamer },
                    onOpenScreenTime = { screen = Screen.ScreenTime },
                    onOpenChat = { screen = Screen.Chat },
                    onOpenUpdate = { screen = Screen.Update },
                )
                Screen.Sleep -> SleepScreen(
                    connState = connState,
                    preset = sleepPreset,
                    onPresetConsumed = { sleepPreset = null },
                    onBack = { screen = Screen.Home },
                    onOpenConnect = vm::openConnectSheet,
                    onOpenChat = { screen = Screen.Chat },
                    onMessage = { vm.emitMessage(it) },
                    onDataChanged = { vm.refreshHomeData() },
                )
                Screen.Freeze -> FreezeScreen(
                    connState = connState,
                    onBack = { screen = Screen.Home },
                    onOpenConnect = vm::openConnectSheet,
                    onMessage = { vm.emitMessage(it) },
                )
                Screen.Play -> PlayScreen(
                    state = playState,
                    connState = connState,
                    profile = playProfile,
                    onBack = { screen = Screen.Home },
                    onPlay = { mode, username, place -> vm.play(mode, username, place) },
                    onRestore = vm::restorePlay,
                    onSyncState = vm::syncPlayStateOnOpen,
                    onOpenConnect = vm::openConnectSheet,
                )
                Screen.Screamer -> ScreamerScreen(
                    connState = connState,
                    onBack = { screen = Screen.Home },
                    onOpenConnect = vm::openConnectSheet,
                    onMessage = { vm.emitMessage(it) },
                )
                Screen.ScreenTime -> ScreenTimeScreen(
                    connState = connState,
                    onBack = { screen = Screen.Home },
                    onOpenConnect = vm::openConnectSheet,
                    onMessage = { vm.emitMessage(it) },
                )
                Screen.Chat -> ChatScreen(
                    connState = connState,
                    onBack = { screen = Screen.Home },
                    onOpenConnect = vm::openConnectSheet,
                    onMessage = { vm.emitMessage(it) },
                )
                Screen.Update -> UpdateScreen(
                    vm = vm,
                    connState = connState,
                    onBack = { screen = Screen.Home },
                    onOpenConnect = vm::openConnectSheet,
                    onMessage = { vm.emitMessage(it) },
                )
            }
        }

        SnackbarHost(
            hostState = snackbarHostState,
            modifier = Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(horizontal = 16.dp, vertical = 12.dp),
        ) { data ->
            NightPanel(shape = RoundedCornerShape(18.dp), accent = BbdColors.Amber) {
                Row(
                    modifier = Modifier.padding(start = 16.dp, end = 18.dp, top = 13.dp, bottom = 13.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(modifier = Modifier.size(6.dp).clip(CircleShape).background(BbdColors.Amber))
                    Spacer(Modifier.width(11.dp))
                    Text(data.visuals.message, style = BbdTypography.bodyMedium.copy(fontWeight = FontWeight.Medium), color = BbdColors.Ivory)
                }
            }
        }
    }

    if (sheetVisible) {
        val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
        ModalBottomSheet(
            onDismissRequest = { vm.closeConnectSheet() },
            sheetState = sheetState,
            containerColor = BbdColors.Ink1,
            contentColor = BbdColors.Ivory,
            shape = RoundedCornerShape(topStart = 30.dp, topEnd = 30.dp),
            dragHandle = {
                Box(
                    modifier = Modifier
                        .padding(top = 10.dp, bottom = 8.dp)
                        .size(width = 38.dp, height = 3.dp)
                        .clip(RoundedCornerShape(50))
                        .background(BbdColors.Amber.copy(alpha = 0.7f))
                )
            },
            contentWindowInsets = { WindowInsets(0, 0, 0, 0) },
        ) {
            ConnectSheetContent(
                connState = connState,
                pairing = pairing,
                discovery = discovery,
                onDismiss = vm::closeConnectSheet,
                onScan = { vm.startDiscovery(auto = false) },
                onPair = { host, port, offer -> vm.pairWith(host, port, offer) },
                onCancelPairing = vm::cancelPairing,
                onReconnect = {
                    vm.retryConnection()
                    vm.closeConnectSheet()
                },
                onForget = vm::forgetPc,
                onFinishSuccess = vm::finishPairingSuccess,
            )
        }
    }
}

package com.byebyedima.mobile.ui.screens

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathOperation
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.ChatMessage
import com.byebyedima.mobile.core.LockState
import com.byebyedima.mobile.core.StickerPack
import com.byebyedima.mobile.core.formatChatTime
import com.byebyedima.mobile.core.formatClockTime
import com.byebyedima.mobile.core.formatHms
import com.byebyedima.mobile.core.formatPlanDuration
import com.byebyedima.mobile.data.SleepDebugPreset
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.components.AccentIconTile
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.NightBackground
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.NightTag
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.components.TimeWheelRow
import com.byebyedima.mobile.ui.components.bbdFieldColors
import com.byebyedima.mobile.ui.components.bounceClick
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdMono
import com.byebyedima.mobile.ui.theme.BbdTypography
import java.util.Calendar
import kotlin.math.cos
import kotlin.math.sin
import kotlinx.coroutines.delay

/**
 * ByeByeDima Lock ("Сон"): wheel time pickers (hours / minutes / seconds) for start
 * delay and duration, a live 24h plan dial, parent PIN, and the active countdown
 * with quick chat to the PC screen.
 */
@Composable
fun SleepScreen(
    connState: ConnectionUiState,
    preset: SleepDebugPreset?,
    onPresetConsumed: () -> Unit,
    onBack: () -> Unit,
    onOpenConnect: () -> Unit,
    onOpenChat: () -> Unit,
    onMessage: (String) -> Unit,
    onDataChanged: () -> Unit,
    lockVm: LockViewModel = viewModel(),
    chatVm: ChatViewModel = viewModel(),
) {
    val lockUi by lockVm.state.collectAsStateWithLifecycle()
    val chatState by chatVm.state.collectAsStateWithLifecycle()
    val connected = connState.status == ConnectionStatus.CONNECTED
    val lifecycleOwner = LocalLifecycleOwner.current

    LaunchedEffect(Unit) {
        lockVm.events.collect { onMessage(it) }
    }
    LaunchedEffect(connected) {
        if (connected) {
            lockVm.refresh(showSpinner = lockUi.lock == null)
            chatVm.refresh(showSpinner = chatState.messages.isEmpty())
            lifecycleOwner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                var tick = 0
                while (true) {
                    delay(700)
                    lockVm.refresh()
                    tick += 1
                    if (tick % 2 == 0) chatVm.refresh()
                }
            }
        }
    }
    LaunchedEffect(lockUi.lock?.state) {
        onDataChanged()
    }

    NightBackground(modifier = Modifier.fillMaxSize(), accent = BbdColors.Amber) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(4.dp))
            ScreenHeader(title = "Сон", onBack = onBack)
            AnimatedContent(
                targetState = when {
                    !connected && lockUi.lock == null -> "offline"
                    lockUi.lock == null -> "loading"
                    lockUi.lock?.state == "scheduled" || lockUi.lock?.state == "locked" -> "active"
                    else -> "setup"
                },
                transitionSpec = {
                    (fadeIn(tween(320)) + scaleIn(tween(380), initialScale = 0.97f)) togetherWith fadeOut(tween(180))
                },
                label = "lock-mode",
            ) { mode ->
                when (mode) {
                    "offline" -> OfflineLockView(onOpenConnect = onOpenConnect)
                    "loading" -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = BbdColors.Amber, strokeWidth = 2.5.dp, modifier = Modifier.size(28.dp))
                    }
                    "active" -> LockActiveView(
                        lock = lockUi.lock!!,
                        connected = connected,
                        cancelling = lockUi.cancelling,
                        chatState = chatState,
                        onCancel = { lockVm.cancelSchedule() },
                        onSendChat = { text, clear -> chatVm.send(text) { clear() } },
                        onOpenChat = onOpenChat,
                        onClearChatError = { chatVm.clearSendError() },
                    )
                    else -> LockSetupView(
                        connected = connected,
                        scheduling = lockUi.scheduling,
                        error = lockUi.error,
                        preset = preset,
                        onPresetConsumed = onPresetConsumed,
                        onSchedule = { delaySec, durationSec, pin ->
                            lockVm.schedule(delaySec, durationSec, pin) { onDataChanged() }
                        },
                        onClearError = { lockVm.clearError() },
                    )
                }
            }
        }
    }
}

@Composable
private fun OfflineLockView(onOpenConnect: () -> Unit) {
    Column(
        modifier = Modifier.fillMaxSize().padding(horizontal = 20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        EmptyState(
            icon = R.drawable.ic_moon,
            title = "ПК не подключён",
            subtitle = "Сон настраивается с телефона.",
            accent = BbdColors.Amber,
        )
        Spacer(Modifier.height(10.dp))
        GradientButton(
            text = "Подключить компьютер",
            onClick = onOpenConnect,
            gradient = BbdColors.GradSleep,
            modifier = Modifier.fillMaxWidth(),
            icon = R.drawable.ic_wifi,
        )
    }
}

// ---------------------------------------------------------------------------
// Setup: wheels + plan dial + PIN
// ---------------------------------------------------------------------------

@Composable
private fun LockSetupView(
    connected: Boolean,
    scheduling: Boolean,
    error: String?,
    preset: SleepDebugPreset?,
    onPresetConsumed: () -> Unit,
    onSchedule: (Long, Long, String) -> Unit,
    onClearError: () -> Unit,
) {
    var delayH by rememberSaveable { mutableStateOf(0) }
    var delayM by rememberSaveable { mutableStateOf(0) }
    var delayS by rememberSaveable { mutableStateOf(0) }
    var durH by rememberSaveable { mutableStateOf(8) }
    var durM by rememberSaveable { mutableStateOf(0) }
    var durS by rememberSaveable { mutableStateOf(0) }
    var pin by rememberSaveable { mutableStateOf("") }
    var autoSubmitPin by rememberSaveable { mutableStateOf<String?>(null) }
    var presetSubmitted by rememberSaveable { mutableStateOf(false) }

    val delaySec = delayH * 3600L + delayM * 60L + delayS
    val durationSec = durH * 3600L + durM * 60L + durS
    val durationValid = durationSec in 5L..86400L
    val pinValid = pin.length in 4..6 && pin.all { it.isDigit() }
    val canSubmit = connected && durationValid && pinValid && !scheduling

    // Debug automation preset (adb intent): fill wheels, and submit once when a PIN is given.
    LaunchedEffect(preset, connected) {
        if (preset != null) {
            delayH = (preset.startDelaySec / 3600).toInt().coerceIn(0, 23)
            delayM = ((preset.startDelaySec % 3600) / 60).toInt().coerceIn(0, 59)
            delayS = (preset.startDelaySec % 60).toInt().coerceIn(0, 59)
            durH = (preset.durationSec / 3600).toInt().coerceIn(0, 23)
            durM = ((preset.durationSec % 3600) / 60).toInt().coerceIn(0, 59)
            durS = (preset.durationSec % 60).toInt().coerceIn(0, 59)
            if (preset.pin != null) {
                val cleanPin = preset.pin.filter { it.isDigit() }.take(6)
                pin = cleanPin
                autoSubmitPin = cleanPin
            }
            onPresetConsumed()
        }
    }
    LaunchedEffect(autoSubmitPin, presetSubmitted, connected, pinValid, durationValid, delaySec, durationSec) {
        if (!presetSubmitted && autoSubmitPin != null && connected && pin == autoSubmitPin && pinValid && durationValid) {
            presetSubmitted = true
            onSchedule(delaySec, durationSec, pin)
        }
    }

    val startAtMs = remember(delaySec) { System.currentTimeMillis() + delaySec * 1000L }
    val endAtMs = startAtMs + durationSec * 1000L

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .imePadding()
            .padding(horizontal = 18.dp),
    ) {
        Spacer(Modifier.height(6.dp))
        Text(
            text = buildAnnotatedString {
                append("Дима,\nпора спать")
                withStyle(SpanStyle(color = BbdColors.Amber)) { append(".") }
            },
            style = BbdTypography.displayMedium.copy(fontSize = 46.sp, lineHeight = 46.sp),
            color = BbdColors.Ivory,
            modifier = Modifier.padding(start = 2.dp),
        )
        Spacer(Modifier.height(12.dp))

        // ---- Live plan dial ---------------------------------------------------
        NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(26.dp), accent = BbdColors.Amber) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(start = 12.dp, end = 16.dp, top = 14.dp, bottom = 14.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                PlanDial(startAtMs = startAtMs, durationSec = durationSec, modifier = Modifier.size(112.dp))
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    PlanTimeRow(label = "Начало", time = formatClockTime(startAtMs), sub = if (delaySec <= 0) "сейчас" else "через ${formatPlanDuration(delaySec)}", accent = BbdColors.Sky)
                    Spacer(Modifier.height(8.dp))
                    Box(Modifier.fillMaxWidth().height(1.dp).background(BbdColors.Line.copy(alpha = 0.6f)))
                    Spacer(Modifier.height(8.dp))
                    PlanTimeRow(
                        label = "Конец",
                        time = formatClockTime(endAtMs),
                        sub = if (durationValid) formatPlanDuration(durationSec) else "минимум 5 секунд",
                        accent = if (durationValid) BbdColors.Amber else BbdColors.Coral,
                    )
                }
            }
        }
        Spacer(Modifier.height(10.dp))

        // ---- Start delay wheels ----------------------------------------------
        NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(26.dp), accent = BbdColors.Sky) {
            Column(Modifier.padding(horizontal = 12.dp, vertical = 12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp)) {
                    Text("Начать через", style = BbdTypography.titleMedium.copy(fontSize = 16.sp, fontWeight = FontWeight.Bold), color = BbdColors.Ivory)
                    Spacer(Modifier.weight(1f))
                    if (delaySec > 0) {
                        Text(
                            text = "Сейчас",
                            style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                            color = BbdColors.Amber,
                            modifier = Modifier
                                .clip(RoundedCornerShape(9.dp))
                                .clickable { delayH = 0; delayM = 0; delayS = 0; onClearError() }
                                .padding(horizontal = 8.dp, vertical = 4.dp),
                        )
                    }
                }
                Spacer(Modifier.height(4.dp))
                TimeWheelRow(
                    hours = delayH,
                    minutes = delayM,
                    seconds = delayS,
                    onHours = { delayH = it; onClearError() },
                    onMinutes = { delayM = it; onClearError() },
                    onSeconds = { delayS = it; onClearError() },
                    accent = BbdColors.Sky,
                )
            }
        }
        Spacer(Modifier.height(10.dp))

        // ---- Duration wheels --------------------------------------------------
        NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(26.dp), accent = BbdColors.Amber) {
            Column(Modifier.padding(horizontal = 12.dp, vertical = 12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp)) {
                    Text("Длительность", style = BbdTypography.titleMedium.copy(fontSize = 16.sp, fontWeight = FontWeight.Bold), color = BbdColors.Ivory)
                    Spacer(Modifier.weight(1f))
                    Text(
                        text = if (durationValid) formatPlanDuration(durationSec) else "от 5 секунд",
                        style = BbdTypography.labelMedium.copy(fontFamily = BbdMono, fontWeight = FontWeight.SemiBold),
                        color = if (durationValid) BbdColors.Amber else BbdColors.Coral,
                    )
                }
                Spacer(Modifier.height(4.dp))
                TimeWheelRow(
                    hours = durH,
                    minutes = durM,
                    seconds = durS,
                    onHours = { durH = it; onClearError() },
                    onMinutes = { durM = it; onClearError() },
                    onSeconds = { durS = it; onClearError() },
                    accent = BbdColors.Amber,
                )
            }
        }
        Spacer(Modifier.height(10.dp))

        // ---- Parent PIN --------------------------------------------------------
        NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(26.dp), accent = BbdColors.AmberHi) {
            Column(Modifier.padding(14.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    AccentIconTile(icon = R.drawable.ic_lock, accent = BbdColors.AmberHi, size = 36.dp, iconSize = 18.dp)
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text("PIN родителя", style = BbdTypography.titleMedium.copy(fontSize = 16.sp, fontWeight = FontWeight.Bold), color = BbdColors.Ivory)
                        Text("Снятие блокировки на ПК", style = BbdTypography.labelSmall, color = BbdColors.Muted)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                        repeat(6) { i ->
                            val filled = i < pin.length
                            Box(
                                Modifier
                                    .size(9.dp)
                                    .clip(CircleShape)
                                    .background(if (filled) BbdColors.Amber else Color.Transparent)
                                    .border(1.dp, if (filled) BbdColors.Amber else BbdColors.Dim, CircleShape)
                            )
                        }
                    }
                }
                Spacer(Modifier.height(10.dp))
                OutlinedTextField(
                    value = pin,
                    onValueChange = { value -> pin = value.filter { it.isDigit() }.take(6); onClearError() },
                    placeholder = { Text("4–6 цифр") },
                    singleLine = true,
                    isError = pin.isNotEmpty() && !pinValid,
                    visualTransformation = PasswordVisualTransformation(),
                    shape = RoundedCornerShape(15.dp),
                    colors = bbdFieldColors(BbdColors.AmberHi),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    text = "Аварийный код — в RECOVERY.txt на ПК.",
                    style = BbdTypography.labelSmall,
                    color = BbdColors.Dim,
                )
            }
        }
        Spacer(Modifier.height(12.dp))

        if (error != null) {
            InlineError(error, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
        }
        GradientButton(
            text = when {
                scheduling -> "Запускаем…"
                delaySec <= 0 -> "Заблокировать сейчас"
                else -> "Запланировать на ${formatClockTime(startAtMs)}"
            },
            onClick = { onSchedule(delaySec, durationSec, pin) },
            modifier = Modifier.fillMaxWidth(),
            gradient = BbdColors.GradSleep,
            enabled = canSubmit,
            loading = scheduling,
            icon = if (delaySec <= 0) R.drawable.ic_lock else R.drawable.ic_moon,
            height = 58.dp,
        )
        Spacer(Modifier.height(10.dp))
        Text(
            text = "Окончание автоматическое · Ctrl+Alt+Del не блокируется",
            style = BbdTypography.labelSmall,
            color = BbdColors.Dim,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(18.dp))
    }
}

@Composable
private fun PlanTimeRow(label: String, time: String, sub: String, accent: Color) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        Box(Modifier.width(3.dp).height(26.dp).clip(RoundedCornerShape(50)).background(accent.copy(alpha = 0.85f)))
        Spacer(Modifier.width(9.dp))
        Column(Modifier.weight(1f)) {
            Text(label, style = BbdTypography.labelSmall, color = BbdColors.Muted)
            Text(
                text = time,
                style = BbdTypography.titleLarge.copy(fontFamily = BbdMono, fontSize = 21.sp, fontWeight = FontWeight.Bold),
                color = BbdColors.Ivory,
            )
        }
        Text(sub, style = BbdTypography.labelSmall.copy(fontSize = 10.5.sp), color = BbdColors.Muted, textAlign = TextAlign.End, maxLines = 2)
    }
}

/** 24-hour ring with the planned lock interval drawn as an amber arc. */
@Composable
private fun PlanDial(startAtMs: Long, durationSec: Long, modifier: Modifier = Modifier) {
    val cal = remember(startAtMs) { Calendar.getInstance().apply { timeInMillis = startAtMs } }
    val startFrac = (cal.get(Calendar.HOUR_OF_DAY) * 3600 + cal.get(Calendar.MINUTE) * 60 + cal.get(Calendar.SECOND)) / 86400f
    val sweepFrac = (durationSec / 86400f).coerceIn(0f, 1f)
    val animatedStart by animateFloatAsState(startFrac, spring(dampingRatio = 0.82f, stiffness = 180f), label = "plan-start")
    val animatedSweep by animateFloatAsState(sweepFrac, spring(dampingRatio = 0.82f, stiffness = 180f), label = "plan-sweep")
    Canvas(modifier = modifier) {
        val c = Offset(size.width / 2f, size.height / 2f)
        val outer = size.minDimension * 0.45f
        val arcR = size.minDimension * 0.34f
        for (i in 0 until 24) {
            val a = Math.toRadians(i * 15.0 - 90.0)
            val major = i % 6 == 0
            val r1 = outer - (if (major) 5f else 2.5f) * density
            drawLine(
                color = if (major) BbdColors.Muted.copy(alpha = 0.7f) else BbdColors.Dim.copy(alpha = 0.55f),
                start = Offset(c.x + cos(a).toFloat() * r1, c.y + sin(a).toFloat() * r1),
                end = Offset(c.x + cos(a).toFloat() * outer, c.y + sin(a).toFloat() * outer),
                strokeWidth = (if (major) 1.7f else 1f) * density,
                cap = StrokeCap.Round,
            )
        }
        drawCircle(BbdColors.Line.copy(alpha = 0.7f), radius = arcR, center = c, style = Stroke(1.2f * density))
        val startAngle = -90f + animatedStart * 360f
        if (animatedSweep > 0.001f) {
            drawArc(
                brush = Brush.sweepGradient(listOf(BbdColors.Amber, BbdColors.AmberHi, BbdColors.Amber), center = c),
                startAngle = startAngle,
                sweepAngle = animatedSweep * 360f,
                useCenter = false,
                topLeft = Offset(c.x - arcR, c.y - arcR),
                size = Size(arcR * 2f, arcR * 2f),
                style = Stroke(width = 6f * density, cap = StrokeCap.Round),
            )
        }
        val sa = Math.toRadians(startAngle.toDouble())
        drawCircle(BbdColors.Ivory, radius = 3.4f * density, center = Offset(c.x + cos(sa).toFloat() * arcR, c.y + sin(sa).toFloat() * arcR))
        val ea = Math.toRadians((startAngle + animatedSweep * 360f).toDouble())
        drawCircle(BbdColors.AmberHi, radius = 3.4f * density, center = Offset(c.x + cos(ea).toFloat() * arcR, c.y + sin(ea).toFloat() * arcR))
        // Crescent in the middle.
        val mr = size.minDimension * 0.095f
        val outerC = Path().apply { addOval(Rect(c.x - mr, c.y - mr, c.x + mr, c.y + mr)) }
        val cutC = Path().apply {
            addOval(Rect(c.x - mr + mr * 0.62f, c.y - mr - mr * 0.34f, c.x - mr + mr * 0.62f + mr * 1.72f, c.y - mr - mr * 0.34f + mr * 1.72f))
        }
        val crescent = Path().apply { op(outerC, cutC, PathOperation.Difference) }
        drawPath(crescent, BbdColors.Ivory.copy(alpha = 0.92f))
    }
}

// ---------------------------------------------------------------------------
// Active: scheduled or locked
// ---------------------------------------------------------------------------

@Composable
private fun LockActiveView(
    lock: LockState,
    connected: Boolean,
    cancelling: Boolean,
    chatState: ChatUiState,
    onCancel: () -> Unit,
    onSendChat: (String, () -> Unit) -> Unit,
    onOpenChat: () -> Unit,
    onClearChatError: () -> Unit,
) {
    val scheduled = lock.state == "scheduled"
    val skewMs = remember(lock) { (lock.serverTime * 1000.0 - System.currentTimeMillis()).toLong() }
    val nowMs by produceState(initialValue = System.currentTimeMillis()) {
        while (true) {
            value = System.currentTimeMillis()
            delay(250)
        }
    }
    val endAtMs = ((lock.endAt ?: 0.0) * 1000.0).toLong()
    val startAtMs = ((lock.startAt ?: 0.0) * 1000.0).toLong()
    val remainingSec = ((endAtMs - (nowMs + skewMs)) / 1000.0).toLong().coerceAtLeast(0L)
    val untilStartSec = ((startAtMs - (nowMs + skewMs)) / 1000.0).toLong().coerceAtLeast(0L)
    val total = (endAtMs - startAtMs).coerceAtLeast(1L).toFloat()
    val progress = if (scheduled) 0f else (1f - remainingSec * 1000f / total).coerceIn(0f, 1f)
    var composer by rememberSaveable { mutableStateOf("") }
    val accent = if (scheduled) BbdColors.Sky else BbdColors.Amber

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .imePadding()
            .padding(horizontal = 18.dp),
    ) {
        Spacer(Modifier.height(6.dp))
        if (!connected) {
            InlineError("Нет связи · последнее известное состояние", modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(8.dp))
        }

        // ---- Countdown hero ---------------------------------------------------
        NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(30.dp), accent = accent) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 16.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    StatusDot(color = if (scheduled) BbdColors.Sky else BbdColors.Mint, size = 7.dp, pulsing = true)
                    Spacer(Modifier.width(5.dp))
                    Text(
                        text = if (scheduled) "Запланировано" else "ПК заблокирован",
                        style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                        color = if (scheduled) BbdColors.Sky else BbdColors.Mint,
                    )
                }
                Spacer(Modifier.height(6.dp))
                CountdownDial(
                    progress = progress,
                    accent = accent,
                    countdown = formatHms(if (scheduled) untilStartSec else remainingSec),
                    caption = if (scheduled) "до начала" else "до ${formatClockTime(endAtMs)}",
                    modifier = Modifier.size(224.dp),
                )
                Spacer(Modifier.height(8.dp))
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ActiveInfoTile(label = "Начало", value = formatClockTime(startAtMs), modifier = Modifier.weight(1f))
                    ActiveInfoTile(label = "Конец", value = formatClockTime(endAtMs), modifier = Modifier.weight(1f))
                }
                Spacer(Modifier.height(8.dp))
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ActiveInfoTile(label = "PIN на ПК", value = "•".repeat((lock.pinLen ?: 4).coerceIn(4, 6)), modifier = Modifier.weight(1f))
                    ActiveInfoTile(label = "Длительность", value = formatPlanDuration((endAtMs - startAtMs).coerceAtLeast(0L) / 1000L), modifier = Modifier.weight(1f))
                }
            }
        }
        Spacer(Modifier.height(12.dp))

        // ---- Actions ----------------------------------------------------------
        if (scheduled) {
            GradientButton(
                text = if (cancelling) "Отменяем…" else "Отменить расписание",
                onClick = onCancel,
                modifier = Modifier.fillMaxWidth(),
                gradient = BbdColors.GradDanger,
                enabled = connected && !cancelling,
                loading = cancelling,
                icon = R.drawable.ic_close,
                height = 56.dp,
            )
            Spacer(Modifier.height(8.dp))
            GhostButton(
                text = "Изменить время",
                onClick = onCancel,
                modifier = Modifier.fillMaxWidth(),
                enabled = connected && !cancelling,
                icon = R.drawable.ic_clock,
                height = 50.dp,
            )
        } else {
            GradientButton(
                text = if (cancelling) "Снимаем блокировку…" else "Снять блокировку",
                onClick = onCancel,
                modifier = Modifier.fillMaxWidth(),
                gradient = BbdColors.GradSleep,
                enabled = connected && !cancelling,
                loading = cancelling,
                icon = R.drawable.ic_lock,
                height = 56.dp,
            )
        }
        Spacer(Modifier.height(16.dp))

        // ---- Inline quick chat ------------------------------------------------
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Text("На экран", style = BbdTypography.titleMedium.copy(fontWeight = FontWeight.Bold), color = BbdColors.Ivory)
            Spacer(Modifier.weight(1f))
            Row(
                modifier = Modifier
                    .clip(RoundedCornerShape(10.dp))
                    .clickable(onClick = onOpenChat)
                    .padding(horizontal = 6.dp, vertical = 5.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("Открыть чат", style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.Amber)
                Spacer(Modifier.width(2.dp))
                Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, tint = BbdColors.Amber, modifier = Modifier.size(15.dp))
            }
        }
        Spacer(Modifier.height(6.dp))
        NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(24.dp)) {
            Column(Modifier.padding(12.dp)) {
                val recent = chatState.messages.takeLast(3)
                if (recent.isEmpty()) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Image(painterResource(R.drawable.sticker_moon), contentDescription = null, modifier = Modifier.size(36.dp))
                        Spacer(Modifier.width(8.dp))
                        Text("Пусто. Напишите на экран ПК.", style = BbdTypography.labelMedium, color = BbdColors.Muted)
                    }
                } else {
                    recent.forEachIndexed { index, msg ->
                        if (index > 0) {
                            Spacer(Modifier.height(6.dp))
                            Box(Modifier.fillMaxWidth().height(1.dp).background(BbdColors.Line.copy(alpha = 0.45f)))
                            Spacer(Modifier.height(6.dp))
                        }
                        ActiveChatRow(msg)
                    }
                }
                if (chatState.sendError != null) {
                    Spacer(Modifier.height(6.dp))
                    Text(chatState.sendError ?: "", style = BbdTypography.labelSmall, color = BbdColors.Coral)
                }
                Spacer(Modifier.height(9.dp))
                Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = composer,
                        onValueChange = { composer = it.take(600); onClearChatError() },
                        placeholder = { Text("Сообщение на экран ПК…") },
                        maxLines = 3,
                        shape = RoundedCornerShape(16.dp),
                        colors = bbdFieldColors(BbdColors.Amber),
                        modifier = Modifier.weight(1f),
                    )
                    val canSend = connected && composer.trim().isNotEmpty() && !chatState.sending
                    val interaction = remember { MutableInteractionSource() }
                    Box(
                        modifier = Modifier
                            .size(50.dp)
                            .clip(RoundedCornerShape(16.dp))
                            .background(if (canSend) Brush.verticalGradient(BbdColors.GradChat) else Brush.verticalGradient(listOf(Color(0xFF132033), Color(0xFF101A29))))
                            .border(1.dp, if (canSend) BbdColors.Ivory.copy(alpha = 0.3f) else BbdColors.Line, RoundedCornerShape(16.dp))
                            .bounceClick(interaction, enabled = canSend) {
                                val text = composer.trim()
                                onSendChat(text) { composer = "" }
                            },
                        contentAlignment = Alignment.Center,
                    ) {
                        if (chatState.sending) {
                            CircularProgressIndicator(color = BbdColors.Amber, strokeWidth = 2.2.dp, modifier = Modifier.size(20.dp))
                        } else {
                            Icon(
                                painterResource(R.drawable.ic_send),
                                contentDescription = "Отправить",
                                tint = if (canSend) BbdColors.Ink0 else BbdColors.Dim,
                                modifier = Modifier.size(21.dp),
                            )
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(18.dp))
    }
}

@Composable
private fun ActiveInfoTile(label: String, value: String, modifier: Modifier = Modifier) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(14.dp))
            .background(Color(0xFF0B1421).copy(alpha = 0.72f))
            .border(1.dp, BbdColors.Line, RoundedCornerShape(14.dp))
            .padding(horizontal = 11.dp, vertical = 8.dp),
    ) {
        Text(label, style = BbdTypography.labelSmall.copy(fontSize = 10.5.sp), color = BbdColors.Dim)
        Spacer(Modifier.height(2.dp))
        Text(
            value,
            style = BbdTypography.titleSmall.copy(fontFamily = BbdMono, fontWeight = FontWeight.SemiBold, fontSize = 14.sp),
            color = BbdColors.Ivory,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
private fun CountdownDial(
    progress: Float,
    accent: Color,
    countdown: String,
    caption: String,
    modifier: Modifier = Modifier,
) {
    val animated by animateFloatAsState(progress.coerceIn(0f, 1f), animationSpec = tween(420), label = "lock-progress")
    val transition = rememberInfiniteTransition(label = "lock-dial")
    val breathe by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(2000, easing = LinearEasing), RepeatMode.Reverse),
        label = "lock-breathe",
    )
    Box(modifier = modifier, contentAlignment = Alignment.Center) {
        Canvas(Modifier.matchParentSize()) {
            val c = Offset(size.width / 2f, size.height / 2f)
            val rad = size.minDimension * 0.43f
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(accent.copy(alpha = 0.10f + 0.05f * breathe), Color.Transparent),
                    center = c,
                    radius = rad * 1.2f,
                ),
                radius = rad * 1.2f,
            )
            drawCircle(BbdColors.Line.copy(alpha = 0.7f), radius = rad, center = c, style = Stroke(1.3f * density))
            val ticks = 60
            val active = (ticks * animated).toInt()
            for (i in 0 until ticks) {
                val a = Math.toRadians(i * 360.0 / ticks - 90.0)
                val major = i % 5 == 0
                val r1 = rad - (if (major) 9f else 5.5f) * density
                val r2 = rad - 2f * density
                val col = when {
                    i < active -> accent
                    else -> if (major) BbdColors.Line else BbdColors.Line.copy(alpha = 0.55f)
                }
                drawLine(
                    color = col,
                    start = Offset(c.x + cos(a).toFloat() * r1, c.y + sin(a).toFloat() * r1),
                    end = Offset(c.x + cos(a).toFloat() * r2, c.y + sin(a).toFloat() * r2),
                    strokeWidth = (if (major) 2f else 1.2f) * density,
                    cap = StrokeCap.Round,
                )
            }
            val arcR = rad * 0.84f
            drawArc(
                color = accent,
                startAngle = -90f,
                sweepAngle = maxOf(0.6f, 360f * animated),
                useCenter = false,
                topLeft = Offset(c.x - arcR, c.y - arcR),
                size = Size(arcR * 2f, arcR * 2f),
                style = Stroke(width = 5f * density, cap = StrokeCap.Round),
            )
            val ma = Math.toRadians(-90.0 + 360.0 * animated)
            drawCircle(
                color = BbdColors.Ivory,
                radius = 4.2f * density,
                center = Offset(c.x + cos(ma).toFloat() * arcR, c.y + sin(ma).toFloat() * arcR),
            )
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                text = countdown,
                style = BbdTypography.displayLarge.copy(
                    fontFamily = BbdMono,
                    fontWeight = FontWeight.Bold,
                    fontSize = 27.sp,
                    lineHeight = 31.sp,
                    letterSpacing = (-1).sp,
                ),
                color = BbdColors.Ivory,
            )
            Spacer(Modifier.height(3.dp))
            Text(caption, style = BbdTypography.labelSmall, color = BbdColors.Muted)
        }
    }
}

@Composable
private fun ActiveChatRow(msg: ChatMessage) {
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        when (msg.kind) {
            "sticker" -> Image(
                painterResource(StickerPack.res(msg.sticker)),
                contentDescription = null,
                modifier = Modifier.size(30.dp),
            )
            "photo" -> Icon(
                painterResource(R.drawable.ic_photo),
                contentDescription = null,
                tint = BbdColors.Sky,
                modifier = Modifier.size(20.dp).padding(end = 2.dp),
            )
            else -> Box(
                Modifier
                    .width(3.dp)
                    .height(20.dp)
                    .clip(RoundedCornerShape(50))
                    .background(BbdColors.Amber.copy(alpha = 0.8f))
            )
        }
        Spacer(Modifier.width(8.dp))
        Text(
            text = msg.text.ifBlank {
                when (msg.kind) {
                    "sticker" -> "Стикер"
                    "photo" -> "Фото"
                    else -> ""
                }
            },
            style = BbdTypography.bodySmall.copy(fontWeight = FontWeight.Medium),
            color = BbdColors.Ivory,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        Spacer(Modifier.width(8.dp))
        Text(formatChatTime(msg.createdAt), style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Dim)
        Spacer(Modifier.width(6.dp))
        Icon(
            painterResource(if (msg.status == "shown") R.drawable.ic_check else R.drawable.ic_clock),
            contentDescription = null,
            tint = if (msg.status == "shown") BbdColors.Mint else BbdColors.Sky,
            modifier = Modifier.size(14.dp),
        )
    }
}

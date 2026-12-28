package com.byebyedima.mobile.ui.screens

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.material3.OutlinedTextFieldDefaults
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
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.LockState
import com.byebyedima.mobile.core.formatChatTime
import com.byebyedima.mobile.core.formatClockTime
import com.byebyedima.mobile.core.formatDateTime
import com.byebyedima.mobile.core.formatHms
import com.byebyedima.mobile.core.formatShortDuration
import com.byebyedima.mobile.data.SleepDebugPreset
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.components.AmbientBackground
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GlassSurface
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.GradientText
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography
import java.util.Calendar
import kotlinx.coroutines.delay

/**
 * ByeByeDima Lock (the "Сон" section): schedule a full-screen kiosk-style lock
 * with parent PIN, then monitor/cancel it and chat with the PC screen.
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

    AmbientBackground(
        modifier = Modifier.fillMaxSize(),
        accentA = Color(0xFF7C3AED),
        accentB = Color(0xFF2563EB),
        accentC = Color(0xFF06B6D4),
    ) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(6.dp))
            ScreenHeader(title = "Сон", onBack = onBack)
            AnimatedContent(
                targetState = when {
                    !connected && lockUi.lock == null -> "offline"
                    lockUi.lock == null -> "loading"
                    lockUi.lock?.state == "scheduled" || lockUi.lock?.state == "locked" -> "active"
                    else -> "setup"
                },
                transitionSpec = { fadeIn(tween(280)) togetherWith fadeOut(tween(180)) },
                label = "lock-mode",
            ) { mode ->
                when (mode) {
                    "offline" -> OfflineLockView(onOpenConnect = onOpenConnect)
                    "loading" -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            CircularProgressIndicator(color = Color(0xFFA78BFA), strokeWidth = 3.dp, modifier = Modifier.size(34.dp))
                            Spacer(Modifier.height(12.dp))
                            Text("Проверяем расписание…", style = BbdTypography.bodyMedium, color = BbdColors.TextSecondary)
                        }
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
            icon = R.drawable.ic_desktop,
            title = "Компьютер не подключён",
            subtitle = "ByeByeDima Lock настраивается с телефона. Подключите компьютер, чтобы создать расписание.",
        )
        Spacer(Modifier.height(16.dp))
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
// Setup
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
    var delayMode by rememberSaveable { mutableStateOf("now") }
    var customDelayMin by rememberSaveable { mutableStateOf("30") }
    var durationMode by rememberSaveable { mutableStateOf("1h") }
    var untilHour by rememberSaveable { mutableStateOf("22") }
    var untilMinute by rememberSaveable { mutableStateOf("00") }
    var customDurHours by rememberSaveable { mutableStateOf("1") }
    var customDurMinutes by rememberSaveable { mutableStateOf("0") }
    var pin by rememberSaveable { mutableStateOf("") }
    var autoSubmitPin by rememberSaveable { mutableStateOf<String?>(null) }
    var presetSubmitted by rememberSaveable { mutableStateOf(false) }

    val delaySec: Long = when (delayMode) {
        "5m" -> 300L
        "30m" -> 1800L
        "1h" -> 3600L
        "2h" -> 7200L
        "custom" -> ((customDelayMin.toLongOrNull() ?: 0L).coerceIn(0L, 7L * 24 * 60)) * 60L
        else -> 0L
    }
    val untilDuration = remember(durationMode, untilHour, untilMinute, delaySec) {
        if (durationMode == "until") computeDurationUntil(untilHour, untilMinute, delaySec) else 0L
    }
    val durationSec: Long = when (durationMode) {
        "1h" -> 3600L
        "3h" -> 10800L
        "5h" -> 18000L
        "7h" -> 25200L
        "until" -> untilDuration
        "custom" -> (((customDurHours.toLongOrNull() ?: 0L) * 60L + (customDurMinutes.toLongOrNull() ?: 0L)).coerceIn(0L, 24L * 60L)) * 60L
        else -> 3600L
    }
    val delayValid = delayMode != "custom" || (customDelayMin.toLongOrNull()?.let { it in 0..10080 } == true)
    val durationValid = when (durationMode) {
        "until" -> untilDuration in 5..86400
        "custom" -> durationSec in 5..86400
        else -> true
    }
    val pinValid = pin.length in 4..6 && pin.all { it.isDigit() }
    val canSubmit = connected && delayValid && durationValid && pinValid && !scheduling

    // Debug automation preset: preselect values and (if a PIN is given) submit once.
    LaunchedEffect(preset, connected, pinValid) {
        if (preset != null) {
            when (preset.startDelaySec) {
                0L -> delayMode = "now"
                300L -> delayMode = "5m"
                1800L -> delayMode = "30m"
                3600L -> delayMode = "1h"
                7200L -> delayMode = "2h"
                else -> {
                    delayMode = "custom"
                    customDelayMin = (preset.startDelaySec / 60).coerceAtLeast(0).toString()
                }
            }
            when (preset.durationSec) {
                3600L -> durationMode = "1h"
                10800L -> durationMode = "3h"
                18000L -> durationMode = "5h"
                25200L -> durationMode = "7h"
                else -> {
                    durationMode = "custom"
                    customDurHours = (preset.durationSec / 3600).toString()
                    customDurMinutes = ((preset.durationSec % 3600) / 60).toString()
                }
            }
            if (preset.pin != null) {
                val cleanPin = preset.pin.filter { it.isDigit() }.take(6)
                pin = cleanPin
                autoSubmitPin = cleanPin
            }
            onPresetConsumed()
        }
    }
    LaunchedEffect(autoSubmitPin, presetSubmitted, connected, pinValid, delayValid, durationValid, delaySec, durationSec) {
        if (!presetSubmitted && autoSubmitPin != null && connected && pin == autoSubmitPin && pinValid && delayValid && durationValid) {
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
            .padding(horizontal = 20.dp),
    ) {
        Spacer(Modifier.height(8.dp))
        GradientText(
            text = "Дима,\nпора спать...",
            style = BbdTypography.displayMedium,
            brush = Brush.linearGradient(BbdColors.GradTitle),
            modifier = Modifier.fillMaxWidth(),
            textAlign = TextAlign.Center,
            maxLines = 2,
        )
        Spacer(Modifier.height(6.dp))
        Text(
            text = "ByeByeDima Lock заблокирует компьютер на полный экран. Снять блокировку можно PIN-кодом на ПК, аварийным кодом или с телефона.",
            style = BbdTypography.bodySmall,
            color = BbdColors.TextSecondary,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(16.dp))

        // ---- Start delay -----------------------------------------------------
        GlassSurface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(26.dp),
            background = Brush.linearGradient(listOf(Color(0x1F151530), Color(0x140A0A18))),
            borderBrush = Brush.linearGradient(listOf(Color(0x40C4B5FD), Color(0x149F7AFF))),
        ) {
            Column(Modifier.padding(16.dp)) {
                StepTitle(number = "1", title = "Когда начать блокировку")
                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    val options = listOf("now" to "Сразу", "5m" to "5 мин", "30m" to "30 мин", "1h" to "1 ч", "2h" to "2 ч", "custom" to "Своё")
                    options.forEach { (key, label) ->
                        PresetChip(label = label, selected = delayMode == key, onClick = { delayMode = key; onClearError() })
                    }
                }
                if (delayMode == "custom") {
                    Spacer(Modifier.height(10.dp))
                    OutlinedTextField(
                        value = customDelayMin,
                        onValueChange = { customDelayMin = it.filter { ch -> ch.isDigit() }.take(5) },
                        label = { Text("Через сколько минут (0–10080)") },
                        singleLine = true,
                        isError = !delayValid,
                        shape = RoundedCornerShape(16.dp),
                        colors = lockFieldColors(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                Spacer(Modifier.height(10.dp))
                Text(
                    text = if (delaySec <= 0) "Начало: сразу после нажатия кнопки" else "Начало: ${formatDateTime(startAtMs)} · ${formatShortDuration(delaySec)}",
                    style = BbdTypography.labelMedium,
                    color = Color(0xFFA5B4FC),
                )
            }
        }
        Spacer(Modifier.height(12.dp))

        // ---- Duration --------------------------------------------------------
        GlassSurface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(26.dp),
            background = Brush.linearGradient(listOf(Color(0x1F101A30), Color(0x140A0A18))),
            borderBrush = Brush.linearGradient(listOf(Color(0x4038BDF8), Color(0x149F7AFF))),
        ) {
            Column(Modifier.padding(16.dp)) {
                StepTitle(number = "2", title = "Сколько продлится блокировка")
                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    val options = listOf("1h" to "1 ч", "3h" to "3 ч", "5h" to "5 ч", "7h" to "7 ч", "until" to "До времени", "custom" to "Своё")
                    options.forEach { (key, label) ->
                        PresetChip(label = label, selected = durationMode == key, onClick = { durationMode = key; onClearError() })
                    }
                }
                if (durationMode == "until") {
                    Spacer(Modifier.height(10.dp))
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(
                            value = untilHour,
                            onValueChange = { untilHour = it.filter { ch -> ch.isDigit() }.take(2) },
                            label = { Text("Часы") },
                            singleLine = true,
                            shape = RoundedCornerShape(16.dp),
                            colors = lockFieldColors(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                            modifier = Modifier.weight(1f),
                        )
                        Text(":", style = BbdTypography.titleLarge, color = BbdColors.TextPrimary)
                        OutlinedTextField(
                            value = untilMinute,
                            onValueChange = { untilMinute = it.filter { ch -> ch.isDigit() }.take(2) },
                            label = { Text("Минуты") },
                            singleLine = true,
                            shape = RoundedCornerShape(16.dp),
                            colors = lockFieldColors(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                            modifier = Modifier.weight(1f),
                        )
                    }
                    Spacer(Modifier.height(6.dp))
                    val timeOk = (untilHour.toIntOrNull() ?: 99) in 0..23 && (untilMinute.toIntOrNull() ?: 99) in 0..59
                    Text(
                        text = if (!timeOk) "Укажите время в формате 24 часа (00:00–23:59)" else "Блокировка закончится в ${untilHour.padStart(2, '0')}:${untilMinute.padStart(2, '0')} (ближайшее будущее время)",
                        style = BbdTypography.labelMedium,
                        color = if (timeOk) Color(0xFF7DD3FC) else BbdColors.Danger,
                    )
                }
                if (durationMode == "custom") {
                    Spacer(Modifier.height(10.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(
                            value = customDurHours,
                            onValueChange = { customDurHours = it.filter { ch -> ch.isDigit() }.take(2) },
                            label = { Text("Часов") },
                            singleLine = true,
                            shape = RoundedCornerShape(16.dp),
                            colors = lockFieldColors(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                            modifier = Modifier.weight(1f),
                        )
                        OutlinedTextField(
                            value = customDurMinutes,
                            onValueChange = { customDurMinutes = it.filter { ch -> ch.isDigit() }.take(2) },
                            label = { Text("Минут") },
                            singleLine = true,
                            shape = RoundedCornerShape(16.dp),
                            colors = lockFieldColors(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                            modifier = Modifier.weight(1f),
                        )
                    }
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = if (durationValid) "Длительность: ${formatShortDuration(durationSec)}" else "Минимум 5 секунд, максимум 24 часа",
                        style = BbdTypography.labelMedium,
                        color = if (durationValid) Color(0xFF7DD3FC) else BbdColors.Danger,
                    )
                }
                Spacer(Modifier.height(10.dp))
                val summaryDuration = if (durationMode == "until" && !durationValid) 0L else durationSec
                Text(
                    text = "Окончание: ${formatDateTime(startAtMs + summaryDuration * 1000L)} · ${formatShortDuration(summaryDuration)}",
                    style = BbdTypography.labelMedium,
                    color = Color(0xFFA5B4FC),
                )
            }
        }
        Spacer(Modifier.height(12.dp))

        // ---- Parent PIN ------------------------------------------------------
        GlassSurface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(26.dp),
            background = Brush.linearGradient(listOf(Color(0x1F1A1530), Color(0x140A0A18))),
            borderBrush = Brush.linearGradient(listOf(Color(0x40F0ABFC), Color(0x149F7AFF))),
        ) {
            Column(Modifier.padding(16.dp)) {
                StepTitle(number = "3", title = "PIN родителя")
                Spacer(Modifier.height(4.dp))
                Text(
                    "4–6 цифр. Понадобится, чтобы снять блокировку на экране компьютера.",
                    style = BbdTypography.labelMedium,
                    color = BbdColors.TextSecondary,
                )
                Spacer(Modifier.height(10.dp))
                OutlinedTextField(
                    value = pin,
                    onValueChange = { value -> pin = value.filter { it.isDigit() }.take(6); onClearError() },
                    placeholder = { Text("Например, 1234") },
                    singleLine = true,
                    isError = pin.isNotEmpty() && !pinValid,
                    visualTransformation = PasswordVisualTransformation(),
                    leadingIcon = { Icon(painterResource(R.drawable.ic_lock), contentDescription = null, tint = Color(0xFFC4B5FD), modifier = Modifier.size(20.dp)) },
                    shape = RoundedCornerShape(16.dp),
                    colors = lockFieldColors(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                    modifier = Modifier.fillMaxWidth(),
                )
                if (pin.isNotEmpty() && !pinValid) {
                    Spacer(Modifier.height(5.dp))
                    Text("PIN должен состоять из 4–6 цифр", style = BbdTypography.labelMedium, color = BbdColors.Danger)
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    "Забыли PIN? Аварийный код владельца лежит в файле RECOVERY.txt на компьютере. Блокировку всегда можно снять с телефона.",
                    style = BbdTypography.labelSmall,
                    color = BbdColors.TextTertiary,
                )
            }
        }
        Spacer(Modifier.height(12.dp))

        if (error != null) {
            InlineError(error, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
        }
        GradientButton(
            text = if (scheduling) "Создаём расписание…" else if (delaySec <= 0) "Заблокировать сейчас" else "Запланировать блокировку",
            onClick = { onSchedule(delaySec, durationSec, pin) },
            modifier = Modifier.fillMaxWidth(),
            gradient = BbdColors.GradSleep,
            enabled = canSubmit,
            loading = scheduling,
            icon = if (delaySec <= 0) R.drawable.ic_lock else R.drawable.ic_moon,
            height = 60.dp,
        )
        Spacer(Modifier.height(10.dp))
        Text(
            text = "Блокировка всегда заканчивается сама в заданное время. Ctrl+Alt+Del и системные сочетания Windows не блокируются — это защита от полной блокировки компьютера.",
            style = BbdTypography.labelSmall,
            color = BbdColors.TextTertiary,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(18.dp))
    }
}

@Composable
private fun StepTitle(number: String, title: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(
            modifier = Modifier.size(26.dp).clip(CircleShape).background(Color(0x2E9F8CFF)),
            contentAlignment = Alignment.Center,
        ) {
            Text(number, style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.Bold), color = Color(0xFFC4B5FD))
        }
        Spacer(Modifier.width(9.dp))
        Text(title, style = BbdTypography.titleMedium.copy(fontSize = 16.sp), color = BbdColors.TextPrimary)
    }
}

@Composable
private fun PresetChip(label: String, selected: Boolean, onClick: () -> Unit) {
    val shape = RoundedCornerShape(50)
    val interaction = remember { MutableInteractionSource() }
    Box(
        modifier = Modifier
            .clip(shape)
            .background(
                if (selected) Brush.linearGradient(listOf(Color(0x559F7AFF), Color(0x5538BDF8)))
                else Brush.linearGradient(listOf(Color(0x14FFFFFF), Color(0x0AFFFFFF)))
            )
            .border(1.dp, if (selected) Color(0xFF9F8CFF) else Color(0x26FFFFFF), shape)
            .clickable(interactionSource = interaction, indication = null, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 9.dp),
    ) {
        Text(
            text = label,
            style = BbdTypography.labelMedium.copy(fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium),
            color = if (selected) BbdColors.TextPrimary else BbdColors.TextSecondary,
            maxLines = 1,
        )
    }
}

@Composable
private fun lockFieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = Color(0xFF9F8CFF),
    unfocusedBorderColor = Color(0x33FFFFFF),
    focusedTextColor = BbdColors.TextPrimary,
    unfocusedTextColor = BbdColors.TextPrimary,
    cursorColor = Color(0xFF9F8CFF),
    focusedContainerColor = Color(0x0FFFFFFF),
    unfocusedContainerColor = Color(0x0AFFFFFF),
    focusedLabelColor = Color(0xFFC4B5FD),
    unfocusedLabelColor = BbdColors.TextSecondary,
    focusedPlaceholderColor = BbdColors.TextTertiary,
    unfocusedPlaceholderColor = BbdColors.TextTertiary,
    errorBorderColor = BbdColors.Danger,
    errorLabelColor = BbdColors.Danger,
)

/** Seconds from (now + delay) until the nearest future HH:MM. */
private fun computeDurationUntil(hourStr: String, minuteStr: String, delaySec: Long): Long {
    val hour = hourStr.toIntOrNull() ?: return 0L
    val minute = minuteStr.toIntOrNull() ?: return 0L
    if (hour !in 0..23 || minute !in 0..59) return 0L
    val now = Calendar.getInstance()
    val target = Calendar.getInstance().apply {
        set(Calendar.HOUR_OF_DAY, hour)
        set(Calendar.MINUTE, minute)
        set(Calendar.SECOND, 0)
        set(Calendar.MILLISECOND, 0)
    }
    val earliest = now.timeInMillis + delaySec * 1000L
    if (target.timeInMillis <= earliest) target.add(Calendar.DAY_OF_YEAR, 1)
    return ((target.timeInMillis - now.timeInMillis) / 1000L - delaySec).coerceAtLeast(0L)
}

// ---------------------------------------------------------------------------
// Active scheduled / locked screen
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
    val transition = rememberInfiniteTransition(label = "locked-pulse")
    val pulse by transition.animateFloat(
        initialValue = 0.35f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1200, easing = LinearEasing), RepeatMode.Reverse),
        label = "locked-pulse",
    )
    var composer by rememberSaveable { mutableStateOf("") }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .imePadding()
            .padding(horizontal = 20.dp),
    ) {
        Spacer(Modifier.height(6.dp))
        GradientText(
            text = "Дима,\nпора спать...",
            style = BbdTypography.displayMedium,
            brush = Brush.linearGradient(BbdColors.GradTitle),
            modifier = Modifier.fillMaxWidth(),
            textAlign = TextAlign.Center,
            maxLines = 2,
        )
        Spacer(Modifier.height(12.dp))

        if (!connected) {
            InlineError("Нет связи с компьютером · показано последнее известное состояние", modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
        }

        // ---- Status card -----------------------------------------------------
        GlassSurface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(30.dp),
            background = Brush.linearGradient(
                if (scheduled) listOf(Color(0x331E1B4B), Color(0x22101024))
                else listOf(Color(0x3D4C1D95), Color(0x2B0E4A8A))
            ),
            borderBrush = Brush.linearGradient(
                if (scheduled) listOf(Color(0x8060A5FA), Color(0x339F7AFF))
                else listOf(Color(0xAA9F8CFF), Color(0x667DD3FC))
            ),
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 18.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Row(
                    modifier = Modifier
                        .clip(RoundedCornerShape(50))
                        .background(Color(0x1FFFFFFF))
                        .border(1.dp, Color(0x2EFFFFFF), RoundedCornerShape(50))
                        .padding(horizontal = 12.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    StatusDot(color = if (scheduled) BbdColors.Warning else Color(0xFFA5B4FC), size = 8.dp, pulsing = true)
                    Spacer(Modifier.width(7.dp))
                    Text(
                        text = if (scheduled) "ЗАПЛАНИРОВАНО" else "КОМПЬЮТЕР ЗАБЛОКИРОВАН",
                        style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.Bold, fontSize = 11.5.sp, letterSpacing = 0.6.sp),
                        color = if (scheduled) Color(0xFFFDE68A) else Color(0xFFE0E7FF),
                    )
                }
                Spacer(Modifier.height(14.dp))
                Text(
                    text = formatHms(if (scheduled) untilStartSec else remainingSec),
                    style = BbdTypography.displayLarge.copy(fontSize = 46.sp, letterSpacing = 1.5.sp),
                    color = BbdColors.TextPrimary,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = if (scheduled) "до начала блокировки" else "осталось до автоматического снятия",
                    style = BbdTypography.bodyMedium,
                    color = BbdColors.TextSecondary,
                    textAlign = TextAlign.Center,
                )
                Spacer(Modifier.height(16.dp))
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    LockInfoTile(
                        label = "Начало",
                        value = formatDateTime(startAtMs),
                        modifier = Modifier.weight(1f),
                    )
                    LockInfoTile(
                        label = "Окончание",
                        value = formatDateTime(endAtMs),
                        modifier = Modifier.weight(1f),
                    )
                }
                Spacer(Modifier.height(10.dp))
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    LockInfoTile(
                        label = "PIN на ПК",
                        value = "•".repeat((lock.pinLen ?: 4).coerceIn(4, 6)),
                        modifier = Modifier.weight(1f),
                    )
                    LockInfoTile(
                        label = "Длительность",
                        value = formatShortDuration((endAtMs - startAtMs).coerceAtLeast(0L) / 1000L),
                        modifier = Modifier.weight(1f),
                    )
                }
                if (!scheduled) {
                    Spacer(Modifier.height(12.dp))
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.Center) {
                        Box(Modifier.size(7.dp).clip(CircleShape).background(Color(0xFF7DD3FC).copy(alpha = pulse)))
                        Spacer(Modifier.width(7.dp))
                        Text(
                            "Полноэкранный режим ByeByeDima Lock активен на компьютере",
                            style = BbdTypography.labelMedium,
                            color = Color(0xFFB6C7FF),
                            textAlign = TextAlign.Center,
                        )
                    }
                }
            }
        }
        Spacer(Modifier.height(12.dp))

        // ---- Parent actions --------------------------------------------------
        if (scheduled) {
            GradientButton(
                text = if (cancelling) "Отменяем…" else "Отменить блокировку",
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
                text = "Изменить расписание",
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
        Spacer(Modifier.height(8.dp))
        Text(
            text = "Снять блокировку также можно PIN-кодом или аварийным кодом на экране компьютера. Она всегда закончится сама в указанное время.",
            style = BbdTypography.labelSmall,
            color = BbdColors.TextTertiary,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(14.dp))

        // ---- Inline chat -----------------------------------------------------
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Text("Сообщения на экран", style = BbdTypography.titleMedium, color = BbdColors.TextPrimary)
            Spacer(Modifier.weight(1f))
            Row(
                modifier = Modifier
                    .clip(RoundedCornerShape(50))
                    .clickable(onClick = onOpenChat)
                    .padding(horizontal = 8.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(painterResource(R.drawable.ic_chat), contentDescription = null, tint = Color(0xFFC4B5FD), modifier = Modifier.size(15.dp))
                Spacer(Modifier.width(5.dp))
                Text("Открыть чат", style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = Color(0xFFC4B5FD))
            }
        }
        Spacer(Modifier.height(8.dp))
        GlassSurface(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(24.dp),
            background = Brush.linearGradient(listOf(Color(0x1A141428), Color(0x120A0A16))),
            borderBrush = Brush.linearGradient(listOf(Color(0x33C4B5FD), Color(0x14FFFFFF))),
        ) {
            Column(Modifier.padding(14.dp)) {
                val recent = chatState.messages.takeLast(4)
                if (recent.isEmpty()) {
                    Text(
                        "Сообщения появятся здесь и на экране компьютера на 120 секунд. Можно отправить любое количество сообщений.",
                        style = BbdTypography.labelMedium.copy(lineHeight = 17.sp),
                        color = BbdColors.TextSecondary,
                    )
                } else {
                    recent.forEachIndexed { index, msg ->
                        if (index > 0) Spacer(Modifier.height(8.dp))
                        SleepChatRow(text = msg.text, time = formatChatTime(msg.createdAt), shown = msg.status == "shown")
                    }
                }
                if (chatState.sendError != null) {
                    Spacer(Modifier.height(8.dp))
                    Text(chatState.sendError ?: "", style = BbdTypography.labelMedium, color = BbdColors.Danger)
                }
                Spacer(Modifier.height(10.dp))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = composer,
                        onValueChange = { composer = it.take(600); onClearChatError() },
                        placeholder = { Text("Например: Дима, ложись спать") },
                        maxLines = 3,
                        shape = RoundedCornerShape(16.dp),
                        colors = lockFieldColors(),
                        modifier = Modifier.weight(1f),
                    )
                    val canSend = connected && composer.trim().isNotEmpty() && !chatState.sending
                    Box(
                        modifier = Modifier
                            .size(52.dp)
                            .clip(CircleShape)
                            .background(
                                if (canSend) Brush.linearGradient(BbdColors.GradChat)
                                else Brush.linearGradient(listOf(Color(0x22FFFFFF), Color(0x11FFFFFF)))
                            )
                            .clickable(enabled = canSend) {
                                onSendChat(composer.trim()) { composer = "" }
                            },
                        contentAlignment = Alignment.Center,
                    ) {
                        if (chatState.sending) {
                            CircularProgressIndicator(color = Color(0xFF0B0B14), strokeWidth = 2.5.dp, modifier = Modifier.size(20.dp))
                        } else {
                            Icon(
                                painterResource(R.drawable.ic_play),
                                contentDescription = "Отправить",
                                tint = if (canSend) Color(0xFF0B0B14) else BbdColors.TextTertiary,
                                modifier = Modifier.size(22.dp),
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
private fun LockInfoTile(label: String, value: String, modifier: Modifier = Modifier) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(16.dp))
            .background(Color(0x14FFFFFF))
            .border(1.dp, Color(0x1FFFFFFF), RoundedCornerShape(16.dp))
            .padding(horizontal = 11.dp, vertical = 9.dp),
    ) {
        Text(label, style = BbdTypography.labelSmall, color = BbdColors.TextTertiary)
        Spacer(Modifier.height(2.dp))
        Text(value, style = BbdTypography.labelLarge.copy(fontSize = 14.sp), color = BbdColors.TextPrimary, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
private fun SleepChatRow(text: String, time: String, shown: Boolean) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(
                Brush.linearGradient(
                    if (shown) listOf(Color(0x33A78BFA), Color(0x224F7BFF))
                    else listOf(Color(0x14FFFFFF), Color(0x0AFFFFFF))
                )
            )
            .border(1.dp, if (shown) Color(0x44C4B5FD) else Color(0x1FFFFFFF), RoundedCornerShape(16.dp))
            .padding(horizontal = 12.dp, vertical = 9.dp),
    ) {
        Text(text, style = BbdTypography.bodyMedium.copy(fontWeight = FontWeight.Medium), color = BbdColors.TextPrimary, maxLines = 3, overflow = TextOverflow.Ellipsis)
        Spacer(Modifier.height(4.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(time, style = BbdTypography.labelSmall, color = BbdColors.TextTertiary)
            Spacer(Modifier.weight(1f))
            Icon(
                painterResource(if (shown) R.drawable.ic_check else R.drawable.ic_clock),
                contentDescription = null,
                tint = if (shown) BbdColors.Success else BbdColors.Ice,
                modifier = Modifier.size(13.dp),
            )
            Spacer(Modifier.width(4.dp))
            Text(
                text = if (shown) "Показано" else "Доставлено",
                style = BbdTypography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                color = if (shown) BbdColors.Success else BbdColors.Ice,
            )
        }
    }
}

package com.byebyedima.mobile.ui.screens

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.byebyedima.mobile.R
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.PlayUiState
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.NightBackground
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.NightTag
import com.byebyedima.mobile.ui.components.Reveal
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlin.math.cos
import kotlin.math.sin

/** "Играть": launches the real Roblox Player client on the PC (never a browser). */
@Composable
fun PlayScreen(
    state: PlayUiState,
    connState: ConnectionUiState,
    onBack: () -> Unit,
    onPlayAgain: () -> Unit,
    onRestore: () -> Unit,
    onSyncState: () -> Unit,
    onOpenConnect: () -> Unit,
) {
    LaunchedEffect(Unit) { onSyncState() }
    val connected = connState.status == ConnectionStatus.CONNECTED
    val busy = state is PlayUiState.Sending || state is PlayUiState.Restoring

    NightBackground(modifier = Modifier.fillMaxSize(), accent = BbdColors.Coral) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(4.dp))
            ScreenHeader(title = "Играть", onBack = onBack)
            Column(
                modifier = Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                if (connState.status == ConnectionStatus.NOT_CONFIGURED) {
                    Spacer(Modifier.height(48.dp))
                    EmptyState(
                        icon = R.drawable.ic_gamepad,
                        title = "ПК не подключён",
                        subtitle = "Roblox запускается на компьютере.",
                        accent = BbdColors.Coral,
                    )
                    Spacer(Modifier.height(12.dp))
                    GradientButton(
                        text = "Подключить компьютер",
                        onClick = onOpenConnect,
                        gradient = BbdColors.GradPlay,
                        modifier = Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_wifi,
                    )
                } else {
                    Spacer(Modifier.height(8.dp))
                    PlayStage(
                        sending = state is PlayUiState.Sending,
                        active = state is PlayUiState.Active || state is PlayUiState.Restoring,
                    )
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = "Roblox",
                        style = BbdTypography.headlineLarge.copy(fontSize = 36.sp, lineHeight = 38.sp),
                        color = BbdColors.Ivory,
                    )
                    Spacer(Modifier.height(4.dp))
                    val isNotInstalled = state is PlayUiState.Error && state.code == "roblox_not_installed"
                    val subtitle = when {
                        isNotInstalled -> "Roblox Player не найден на ПК"
                        state is PlayUiState.Idle -> "Roblox Player на ПК, не в браузере"
                        state is PlayUiState.Sending -> "Запускаем на ПК…"
                        state is PlayUiState.Active -> if (state.result.foreground) "Окно открыто поверх остальных" else "Запущен, но окно не вышло вперёд"
                        state is PlayUiState.Restoring -> "Возвращаем свёрнутые окна…"
                        state is PlayUiState.Restored -> "Окна возвращены, Roblox открыт"
                        else -> "Не удалось выполнить"
                    }
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = subtitle,
                        style = BbdTypography.bodySmall,
                        color = BbdColors.Muted,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(Modifier.height(14.dp))

                    when (state) {
                        is PlayUiState.Active, is PlayUiState.Restoring -> {
                            val result = if (state is PlayUiState.Active) state.result else (state as PlayUiState.Restoring).result
                            NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp), accent = BbdColors.Mint) {
                                Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
                                    InfoRow("Приложение", result.app.ifBlank { "Roblox Player" })
                                    Spacer(Modifier.height(9.dp))
                                    InfoRow("Файл", result.exe.substringAfterLast('\\').ifBlank { "RobloxPlayerBeta.exe" })
                                    Spacer(Modifier.height(9.dp))
                                    InfoRow("Запуск", launchMethodLabel(result.method))
                                    Spacer(Modifier.height(9.dp))
                                    InfoRow("Окно впереди", if (result.foreground) "да" else "нет")
                                    Spacer(Modifier.height(9.dp))
                                    InfoRow("Свёрнуто окон", result.minimized.toString())
                                }
                            }
                        }
                        is PlayUiState.Restored -> {
                            NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp), accent = BbdColors.Mint) {
                                Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
                                    InfoRow("Возвращено окон", state.restored.toString())
                                    Spacer(Modifier.height(9.dp))
                                    InfoRow("Roblox", "остался открыт")
                                    Spacer(Modifier.height(9.dp))
                                    InfoRow("Другие приложения", "не закрываются")
                                }
                            }
                        }
                        is PlayUiState.Error -> {
                            if (isNotInstalled) {
                                NightPanel(
                                    modifier = Modifier.fillMaxWidth(),
                                    shape = RoundedCornerShape(22.dp),
                                    accent = BbdColors.Coral,
                                ) {
                                    Column(
                                        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 14.dp),
                                        horizontalAlignment = Alignment.CenterHorizontally,
                                    ) {
                                        Icon(painterResource(R.drawable.ic_error), contentDescription = null, tint = BbdColors.Coral, modifier = Modifier.size(26.dp))
                                        Spacer(Modifier.height(6.dp))
                                        Text("Нет Roblox Player", style = BbdTypography.titleMedium, color = BbdColors.Ivory)
                                        Spacer(Modifier.height(3.dp))
                                        Text(
                                            "Установите Roblox Player с roblox.com и повторите.",
                                            style = BbdTypography.bodySmall,
                                            color = BbdColors.Muted,
                                            textAlign = TextAlign.Center,
                                        )
                                    }
                                }
                            } else {
                                InlineError(state.message, modifier = Modifier.fillMaxWidth())
                            }
                        }
                        else -> {
                            NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp), accent = BbdColors.Coral) {
                                Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
                                    InfoRow("Приложение", "Roblox Player")
                                    Spacer(Modifier.height(9.dp))
                                    InfoRow("Где запустится", "на ПК, не в браузере")
                                    Spacer(Modifier.height(9.dp))
                                    InfoRow("Другие окна", "свернутся, не закроются")
                                }
                            }
                        }
                    }
                    Spacer(Modifier.height(16.dp))
                }
            }

            if (connState.status != ConnectionStatus.NOT_CONFIGURED) {
                Column(modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp)) {
                    when (state) {
                        is PlayUiState.Active, is PlayUiState.Restoring -> {
                            GradientButton(
                                text = if (state is PlayUiState.Restoring) "Возвращаем окна…" else "Вернуть окна",
                                onClick = onRestore,
                                gradient = BbdColors.GradFreeze,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_restore,
                                loading = state is PlayUiState.Restoring,
                                enabled = connected && !busy,
                                height = 56.dp,
                            )
                            Spacer(Modifier.height(8.dp))
                            GhostButton(
                                text = "Запустить снова",
                                onClick = onPlayAgain,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_play,
                                enabled = !busy && connected,
                                height = 48.dp,
                            )
                        }
                        is PlayUiState.Restored -> {
                            GradientButton(
                                text = "Запустить снова",
                                onClick = onPlayAgain,
                                gradient = BbdColors.GradPlay,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_play,
                                enabled = connected,
                                height = 56.dp,
                            )
                            Spacer(Modifier.height(8.dp))
                            GhostButton(
                                text = "Вернуть окна ещё раз",
                                onClick = onRestore,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_restore,
                                enabled = connected,
                                height = 48.dp,
                            )
                        }
                        else -> {
                            GradientButton(
                                text = when {
                                    state is PlayUiState.Sending -> "Запускаем…"
                                    state is PlayUiState.Error && state.code == "roblox_not_installed" -> "Проверить снова"
                                    state is PlayUiState.Error -> "Повторить"
                                    else -> "Запустить Roblox"
                                },
                                onClick = onPlayAgain,
                                gradient = BbdColors.GradPlay,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_play,
                                loading = state is PlayUiState.Sending,
                                enabled = !busy && connected,
                                height = 56.dp,
                            )
                            if (connState.playActive) {
                                Spacer(Modifier.height(8.dp))
                                GhostButton(
                                    text = "Вернуть окна",
                                    onClick = onRestore,
                                    modifier = Modifier.fillMaxWidth(),
                                    icon = R.drawable.ic_restore,
                                    enabled = !busy && connected,
                                    height = 48.dp,
                                )
                            }
                        }
                    }
                    Spacer(Modifier.height(14.dp))
                }
            }
        }
    }
}

private fun launchMethodLabel(method: String): String = when (method) {
    "exe" -> "RobloxPlayerBeta.exe"
    "protocol" -> "системный обработчик"
    "" -> "—"
    else -> method
}

@Composable
private fun PlayStage(sending: Boolean, active: Boolean) {
    val transition = rememberInfiniteTransition(label = "play-stage")
    val spin by transition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(tween(if (sending) 2600 else 20000, easing = LinearEasing), RepeatMode.Restart),
        label = "stage-spin",
    )
    val counterSpin by transition.animateFloat(
        initialValue = 360f,
        targetValue = 0f,
        animationSpec = infiniteRepeatable(tween(if (sending) 5200 else 28000, easing = LinearEasing), RepeatMode.Restart),
        label = "stage-counter",
    )
    val pulse by transition.animateFloat(
        initialValue = 0.96f,
        targetValue = 1.045f,
        animationSpec = infiniteRepeatable(tween(if (active) 900 else 2000, easing = LinearEasing), RepeatMode.Reverse),
        label = "stage-pulse",
    )
    Box(modifier = Modifier.size(196.dp), contentAlignment = Alignment.Center) {
        Canvas(Modifier.matchParentSize()) {
            val c = Offset(size.width / 2f, size.height / 2f)
            val outer = size.minDimension * 0.46f
            // Static tick ring.
            for (i in 0 until 48) {
                val a = Math.toRadians(i * 7.5 - 90.0)
                val major = i % 4 == 0
                val r1 = outer - (if (major) 7f else 3.5f) * density
                drawLine(
                    color = if (major) BbdColors.Muted.copy(alpha = 0.55f) else BbdColors.Dim.copy(alpha = 0.45f),
                    start = Offset(c.x + cos(a).toFloat() * r1, c.y + sin(a).toFloat() * r1),
                    end = Offset(c.x + cos(a).toFloat() * outer, c.y + sin(a).toFloat() * outer),
                    strokeWidth = (if (major) 1.7f else 1f) * density,
                    cap = StrokeCap.Round,
                )
            }
            // Counter-rotating dashed ring.
            rotate(counterSpin, pivot = c) {
                val r = outer * 0.84f
                for (i in 0 until 3) {
                    drawArc(
                        color = (if (active) BbdColors.Mint else BbdColors.Coral).copy(alpha = 0.55f),
                        startAngle = i * 120f,
                        sweepAngle = 58f,
                        useCenter = false,
                        topLeft = Offset(c.x - r, c.y - r),
                        size = Size(r * 2f, r * 2f),
                        style = Stroke(width = 2.2f * density, cap = StrokeCap.Round),
                    )
                }
            }
            // Fast orbit while sending; one companion star otherwise.
            rotate(spin, pivot = c) {
                val r = outer * 0.84f
                drawCircle(BbdColors.AmberHi, radius = 3f * density, center = Offset(c.x, c.y - r))
                if (sending) drawCircle(BbdColors.Coral, radius = 2.2f * density, center = Offset(c.x, c.y + r))
            }
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(BbdColors.Coral.copy(alpha = if (active) 0.20f else 0.10f), Color.Transparent),
                    center = c,
                    radius = outer * 0.95f,
                ),
                radius = outer * 0.95f,
            )
        }
        Box(
            modifier = Modifier
                .size(108.dp)
                .graphicsLayer {
                    scaleX = if (sending) pulse else 1f
                    scaleY = if (sending) pulse else 1f
                }
                .clip(RoundedCornerShape(34.dp))
                .background(Brush.verticalGradient(BbdColors.GradPlay))
                .border(1.dp, BbdColors.Ivory.copy(alpha = 0.35f), RoundedCornerShape(34.dp)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painterResource(R.drawable.ic_gamepad),
                contentDescription = null,
                tint = BbdColors.Ink0,
                modifier = Modifier.size(52.dp),
            )
        }
        if (active) {
            Box(modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = 2.dp)) {
                NightTag("запущен", BbdColors.Mint)
            }
        }
    }
}

@Composable
private fun InfoRow(label: String, value: String) {
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = BbdTypography.bodySmall.copy(fontWeight = FontWeight.Medium), color = BbdColors.Muted)
        Spacer(Modifier.weight(1f))
        Spacer(Modifier.width(12.dp))
        Text(
            value,
            style = BbdTypography.bodySmall.copy(fontWeight = FontWeight.SemiBold),
            color = BbdColors.Ivory,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.End,
        )
    }
}

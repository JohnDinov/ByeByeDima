package com.byebyedima.mobile.ui.screens

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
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
import androidx.compose.foundation.shape.CircleShape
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
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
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
import com.byebyedima.mobile.ui.components.AmbientBackground
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GlassSurface
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography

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

    AmbientBackground(
        modifier = Modifier.fillMaxSize(),
        accentA = Color(0xFFFB7185),
        accentB = Color(0xFFF97316),
        accentC = Color(0xFF8B5CF6),
    ) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(6.dp))
            ScreenHeader(title = "Играть", onBack = onBack)
            Column(
                modifier = Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                if (connState.status == ConnectionStatus.NOT_CONFIGURED) {
                    Spacer(Modifier.height(60.dp))
                    EmptyState(
                        icon = R.drawable.ic_desktop,
                        title = "Компьютер не подключён",
                        subtitle = "Подключите компьютер, чтобы запустить Roblox Player на нём.",
                    )
                    Spacer(Modifier.height(16.dp))
                    GradientButton(
                        text = "Подключить компьютер",
                        onClick = onOpenConnect,
                        gradient = BbdColors.GradPlay,
                        modifier = Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_wifi,
                    )
                } else {
                    Spacer(Modifier.height(10.dp))
                    PlayOrb(sending = state is PlayUiState.Sending, active = state is PlayUiState.Active)
                    Spacer(Modifier.height(16.dp))
                    Text(
                        text = "Roblox",
                        style = BbdTypography.headlineLarge.copy(fontSize = 32.sp),
                        color = BbdColors.TextPrimary,
                    )
                    Spacer(Modifier.height(5.dp))
                    val isNotInstalled = state is PlayUiState.Error && state.code == "roblox_not_installed"
                    val subtitle = when {
                        isNotInstalled -> "Roblox Player не найден на компьютере"
                        state is PlayUiState.Idle -> "Запустим Roblox Player на компьютере — не в браузере"
                        state is PlayUiState.Sending -> "Запускаем Roblox Player на компьютере…"
                        state is PlayUiState.Active -> if (state.result.foreground) "Окно Roblox открыто на переднем плане" else "Roblox запущен, но окно не удалось вывести вперёд"
                        state is PlayUiState.Restoring -> "Возвращаем свёрнутые окна на рабочий стол…"
                        state is PlayUiState.Restored -> "Свёрнутые окна возвращены, Roblox остался открыт"
                        else -> "Не удалось выполнить команду"
                    }
                    Text(
                        text = subtitle,
                        style = BbdTypography.bodyMedium,
                        color = BbdColors.TextSecondary,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(Modifier.height(18.dp))

                    when (state) {
                        is PlayUiState.Active, is PlayUiState.Restoring -> {
                            val result = if (state is PlayUiState.Active) state.result else (state as PlayUiState.Restoring).result
                            GlassSurface(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(24.dp)) {
                                Column(Modifier.padding(horizontal = 18.dp, vertical = 14.dp)) {
                                    InfoRow("Приложение", result.app.ifBlank { "Roblox Player" })
                                    Spacer(Modifier.height(10.dp))
                                    InfoRow("Файл", result.exe.substringAfterLast('\\').ifBlank { "RobloxPlayerBeta.exe" })
                                    Spacer(Modifier.height(10.dp))
                                    InfoRow("Способ запуска", launchMethodLabel(result.method))
                                    Spacer(Modifier.height(10.dp))
                                    InfoRow("Окно на переднем плане", if (result.foreground) "Да" else "Нет")
                                    Spacer(Modifier.height(10.dp))
                                    InfoRow("Свёрнуто окон", result.minimized.toString())
                                }
                            }
                        }
                        is PlayUiState.Restored -> {
                            GlassSurface(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(24.dp)) {
                                Column(Modifier.padding(horizontal = 18.dp, vertical = 14.dp)) {
                                    InfoRow("Возвращено окон", state.restored.toString())
                                    Spacer(Modifier.height(10.dp))
                                    InfoRow("Roblox", "остался открыт")
                                    Spacer(Modifier.height(10.dp))
                                    InfoRow("Другие приложения", "не закрываются")
                                }
                            }
                        }
                        is PlayUiState.Error -> {
                            if (isNotInstalled) {
                                GlassSurface(
                                    modifier = Modifier.fillMaxWidth(),
                                    shape = RoundedCornerShape(24.dp),
                                    background = Brush.linearGradient(listOf(Color(0x26FB7185), Color(0x14101019))),
                                    borderBrush = Brush.linearGradient(listOf(Color(0x66FB7185), Color(0x22FB7185))),
                                ) {
                                    Column(
                                        modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 16.dp),
                                        horizontalAlignment = Alignment.CenterHorizontally,
                                    ) {
                                        Icon(painterResource(R.drawable.ic_error), contentDescription = null, tint = BbdColors.Danger, modifier = Modifier.size(28.dp))
                                        Spacer(Modifier.height(8.dp))
                                        Text("Roblox не установлен", style = BbdTypography.titleMedium, color = BbdColors.TextPrimary)
                                        Spacer(Modifier.height(5.dp))
                                        Text(
                                            "Установите Roblox Player на компьютере (с официального сайта roblox.com) и попробуйте снова. Браузер для запуска игры не используется.",
                                            style = BbdTypography.bodySmall,
                                            color = BbdColors.TextSecondary,
                                            textAlign = TextAlign.Center,
                                        )
                                    }
                                }
                            } else {
                                InlineError(state.message, modifier = Modifier.fillMaxWidth())
                            }
                        }
                        else -> {
                            GlassSurface(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(24.dp)) {
                                Column(Modifier.padding(horizontal = 18.dp, vertical = 14.dp)) {
                                    InfoRow("Приложение", "Roblox Player")
                                    Spacer(Modifier.height(10.dp))
                                    InfoRow("Где запустится", "На компьютере, не в браузере")
                                    Spacer(Modifier.height(10.dp))
                                    InfoRow("Другие окна", "Свернутся, но не закроются")
                                }
                            }
                        }
                    }
                    Spacer(Modifier.height(20.dp))
                }
            }

            if (connState.status != ConnectionStatus.NOT_CONFIGURED) {
                Column(modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp)) {
                    Text(
                        text = "Процессы не закрываются — другие окна только сворачиваются. После игры их можно вернуть одной кнопкой.",
                        style = BbdTypography.labelMedium.copy(fontSize = 12.sp),
                        color = BbdColors.TextTertiary,
                        textAlign = TextAlign.Center,
                        modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp),
                    )
                    val busy = state is PlayUiState.Sending || state is PlayUiState.Restoring
                    when (state) {
                        is PlayUiState.Active, is PlayUiState.Restoring -> {
                            GradientButton(
                                text = if (state is PlayUiState.Restoring) "Возвращаем окна…" else "Вернуть свёрнутые окна",
                                onClick = onRestore,
                                gradient = BbdColors.GradFreeze,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_restore,
                                loading = state is PlayUiState.Restoring,
                                enabled = connected && !busy,
                                height = 58.dp,
                            )
                            Spacer(Modifier.height(10.dp))
                            GhostButton(
                                text = "Запустить Roblox снова",
                                onClick = onPlayAgain,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_play,
                                enabled = !busy && connected,
                            )
                        }
                        is PlayUiState.Restored -> {
                            GradientButton(
                                text = "Запустить Roblox снова",
                                onClick = onPlayAgain,
                                gradient = BbdColors.GradPlay,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_play,
                                enabled = connected,
                                height = 58.dp,
                            )
                            Spacer(Modifier.height(10.dp))
                            GhostButton(
                                text = "Вернуть окна ещё раз",
                                onClick = onRestore,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_restore,
                                enabled = connected,
                            )
                        }
                        else -> {
                            GradientButton(
                                text = when {
                                    state is PlayUiState.Sending -> "Запускаем…"
                                    state is PlayUiState.Error && state.code == "roblox_not_installed" -> "Проверить снова"
                                    state is PlayUiState.Error -> "Попробовать снова"
                                    else -> "Запустить Roblox"
                                },
                                onClick = onPlayAgain,
                                gradient = BbdColors.GradPlay,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_play,
                                loading = state is PlayUiState.Sending,
                                enabled = !busy && connected,
                                height = 58.dp,
                            )
                            if (connState.playActive) {
                                Spacer(Modifier.height(10.dp))
                                GhostButton(
                                    text = "Вернуть свёрнутые окна",
                                    onClick = onRestore,
                                    modifier = Modifier.fillMaxWidth(),
                                    icon = R.drawable.ic_restore,
                                    enabled = !busy && connected,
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
    "protocol" -> "Системный обработчик Roblox"
    "" -> "—"
    else -> method
}

@Composable
private fun PlayOrb(sending: Boolean, active: Boolean) {
    val transition = rememberInfiniteTransition(label = "play-orb")
    val pulse by transition.animateFloat(
        initialValue = 0.96f,
        targetValue = 1.04f,
        animationSpec = infiniteRepeatable(tween(1400, easing = FastOutSlowInEasing), RepeatMode.Reverse),
        label = "orb-pulse",
    )
    val glow by transition.animateFloat(
        initialValue = 0.35f,
        targetValue = 0.75f,
        animationSpec = infiniteRepeatable(tween(1800, easing = FastOutSlowInEasing), RepeatMode.Reverse),
        label = "orb-glow",
    )
    Box(modifier = Modifier.size(170.dp), contentAlignment = Alignment.Center) {
        Canvas(Modifier.matchParentSize()) {
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(Color(0x66FB7185).copy(alpha = (if (sending) glow else 0.35f) * 0.7f), Color.Transparent),
                    radius = size.minDimension / 2,
                ),
                radius = size.minDimension / 2,
            )
            drawCircle(
                color = Color(0x22FB923C),
                radius = size.minDimension * 0.44f,
                style = androidx.compose.ui.graphics.drawscope.Stroke(width = 2.dp.toPx()),
            )
        }
        Box(
            modifier = Modifier
                .size(120.dp)
                .graphicsLayer {
                    val s = if (sending) pulse else 1f
                    scaleX = s
                    scaleY = s
                }
                .clip(CircleShape)
                .background(Brush.linearGradient(BbdColors.GradPlay)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painterResource(R.drawable.ic_gamepad),
                contentDescription = null,
                tint = Color(0xFF170608),
                modifier = Modifier.size(56.dp),
            )
        }
        if (active) {
            Box(modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = 4.dp)) {
                Row(
                    modifier = Modifier
                        .clip(RoundedCornerShape(50))
                        .background(Color(0xCC0C0C15))
                        .padding(horizontal = 12.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    StatusDot(color = BbdColors.Success, size = 8.dp)
                    Spacer(Modifier.width(6.dp))
                    Text("Roblox запущен", style = BbdTypography.labelMedium.copy(fontSize = 12.sp), color = BbdColors.TextPrimary)
                }
            }
        }
    }
}

@Composable
private fun InfoRow(label: String, value: String) {
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = BbdTypography.bodySmall.copy(fontWeight = FontWeight.Medium), color = BbdColors.TextSecondary)
        Spacer(Modifier.weight(1f))
        Spacer(Modifier.width(12.dp))
        Text(value, style = BbdTypography.bodySmall.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.TextPrimary, maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.End)
    }
}

package com.byebyedima.mobile.ui.screens

import androidx.annotation.DrawableRes
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.byebyedima.mobile.BuildConfig
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.formatCompactDuration
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.UpdateBadge
import com.byebyedima.mobile.ui.components.AmbientBackground
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.components.bounceClick
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography

/** Home screen: six large control cards (Сон, Заморозить, Играть, Экранное время, Чат, Обновить). */
@Composable
fun HomeScreen(
    connState: ConnectionUiState,
    updateBadge: UpdateBadge,
    todayScreenTime: Long?,
    lastChatText: String?,
    onOpenConnect: () -> Unit,
    onOpenSleep: () -> Unit,
    onOpenFreeze: () -> Unit,
    onPlay: () -> Unit,
    onOpenScreenTime: () -> Unit,
    onOpenChat: () -> Unit,
    onOpenUpdate: () -> Unit,
) {
    AmbientBackground(
        modifier = Modifier.fillMaxSize(),
        accentA = Color(0xFF6A4DFF),
        accentB = Color(0xFF0EA5E9),
        accentC = Color(0xFFFF4D8D),
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .padding(horizontal = 20.dp)
                .navigationBarsPadding(),
        ) {
            Spacer(Modifier.height(6.dp))
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                ConnectionChip(state = connState, onClick = onOpenConnect, modifier = Modifier.weight(1f, fill = false))
                Spacer(Modifier.width(8.dp))
                Spacer(Modifier.weight(0.001f))
                Text(
                    text = "v${BuildConfig.VERSION_NAME}",
                    style = BbdTypography.labelMedium,
                    color = BbdColors.TextTertiary,
                )
            }
            Spacer(Modifier.height(16.dp))
            Text("Управление", style = BbdTypography.headlineLarge.copy(fontSize = 28.sp), color = BbdColors.TextPrimary)
            Spacer(Modifier.height(3.dp))
            Text(
                text = when {
                    connState.status == ConnectionStatus.CONNECTED && connState.pcLocked -> "Компьютер заблокирован · ByeByeDima Lock"
                    connState.status == ConnectionStatus.CONNECTED -> "Компьютер на связи"
                    connState.status == ConnectionStatus.CONNECTING -> "Подключаемся к компьютеру…"
                    connState.status == ConnectionStatus.OFFLINE && connState.authLost -> "Нужно подключить компьютер заново"
                    connState.status == ConnectionStatus.OFFLINE -> "Компьютер недоступен"
                    else -> "Компьютер пока не подключён"
                },
                style = BbdTypography.bodyMedium,
                color = BbdColors.TextSecondary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(14.dp))

            val compact = LocalConfiguration.current.screenWidthDp < 380
            val titleSize = if (compact) 16.5.sp else 18.5.sp
            val sleepCaption = when {
                connState.pcLocked -> "Компьютер заблокирован"
                else -> "ByeByeDima Lock по расписанию"
            }
            val freezeCaption = if (connState.frozenCount > 0) "Заморожено: ${connState.frozenCount}" else "Приложения компьютера"
            val playCaption = if (connState.playActive) "Roblox уже запущен" else "Roblox на компьютере"
            val screenTimeCaption = when {
                todayScreenTime != null -> "Сегодня: ${formatCompactDuration(todayScreenTime)}"
                else -> "Активность и статистика"
            }
            val chatCaption = if (!lastChatText.isNullOrBlank()) "«${lastChatText}»" else "Сообщения на экран ПК"
            val updateCaption = if (updateBadge.anyAvailable) "Доступно обновление" else "Версия и обновления"

            Column(
                modifier = Modifier.weight(1f).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Row(modifier = Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    ControlCard(
                        title = "Сон",
                        caption = sleepCaption,
                        icon = R.drawable.ic_moon,
                        gradient = BbdColors.GradSleep,
                        highlighted = connState.pcLocked,
                        titleSize = titleSize,
                        onClick = onOpenSleep,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                    ControlCard(
                        title = "Заморозить",
                        caption = freezeCaption,
                        icon = R.drawable.ic_snowflake,
                        gradient = BbdColors.GradFreeze,
                        highlighted = connState.frozenCount > 0,
                        titleSize = titleSize,
                        onClick = onOpenFreeze,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                }
                Row(modifier = Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    ControlCard(
                        title = "Играть",
                        caption = playCaption,
                        icon = R.drawable.ic_gamepad,
                        gradient = BbdColors.GradPlay,
                        highlighted = connState.playActive,
                        titleSize = titleSize,
                        onClick = onPlay,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                    ControlCard(
                        title = "Экранное время",
                        caption = screenTimeCaption,
                        icon = R.drawable.ic_chart,
                        gradient = BbdColors.GradScreenTime,
                        highlighted = todayScreenTime != null && todayScreenTime > 0,
                        titleSize = titleSize,
                        onClick = onOpenScreenTime,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                }
                Row(modifier = Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    ControlCard(
                        title = "Чат",
                        caption = chatCaption,
                        icon = R.drawable.ic_chat,
                        gradient = BbdColors.GradChat,
                        highlighted = !lastChatText.isNullOrBlank(),
                        titleSize = titleSize,
                        onClick = onOpenChat,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                    ControlCard(
                        title = "Обновить",
                        caption = updateCaption,
                        icon = R.drawable.ic_update,
                        gradient = BbdColors.GradUpdate,
                        highlighted = updateBadge.anyAvailable,
                        titleSize = titleSize,
                        onClick = onOpenUpdate,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
private fun ConnectionChip(
    state: ConnectionUiState,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val interaction = remember { MutableInteractionSource() }
    val dotColor = when (state.status) {
        ConnectionStatus.CONNECTED -> BbdColors.Success
        ConnectionStatus.CONNECTING -> BbdColors.Warning
        ConnectionStatus.OFFLINE -> if (state.authLost) BbdColors.Warning else BbdColors.Danger
        ConnectionStatus.NOT_CONFIGURED -> BbdColors.Ice
    }
    val title = when (state.status) {
        ConnectionStatus.CONNECTED -> state.pcName ?: "Компьютер"
        ConnectionStatus.CONNECTING -> state.pcName ?: "Подключение…"
        ConnectionStatus.OFFLINE -> state.pcName ?: "Компьютер недоступен"
        ConnectionStatus.NOT_CONFIGURED -> "Подключить компьютер"
    }
    val subtitle = when (state.status) {
        ConnectionStatus.CONNECTED -> "подключено" + (state.pcVersion?.takeIf { it.isNotBlank() }?.let { " · v$it" } ?: "")
        ConnectionStatus.CONNECTING -> "подключение…"
        ConnectionStatus.OFFLINE -> if (state.authLost) "сопряжение устарело" else "нет связи · нажмите"
        ConnectionStatus.NOT_CONFIGURED -> "автопоиск в Wi-Fi или по IP"
    }
    val shape = RoundedCornerShape(50)
    Row(
        modifier = modifier
            .clip(shape)
            .background(Color(0x14FFFFFF))
            .border(1.dp, Color(0x1FFFFFFF), shape)
            .bounceClick(interaction) { onClick() }
            .padding(start = 13.dp, end = 7.dp, top = 7.dp, bottom = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        StatusDot(
            color = dotColor,
            size = 10.dp,
            pulsing = state.status == ConnectionStatus.CONNECTING || state.status == ConnectionStatus.NOT_CONFIGURED || state.status == ConnectionStatus.OFFLINE,
        )
        Spacer(Modifier.width(9.dp))
        Column(modifier = Modifier.weight(1f, fill = false)) {
            Text(
                text = title,
                style = BbdTypography.titleSmall.copy(fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold),
                color = BbdColors.TextPrimary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = subtitle,
                style = BbdTypography.labelMedium.copy(fontSize = 11.sp),
                color = BbdColors.TextSecondary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(Modifier.width(4.dp))
        Icon(
            painterResource(R.drawable.ic_chevron),
            contentDescription = null,
            tint = BbdColors.TextTertiary,
            modifier = Modifier.size(17.dp),
        )
    }
}

@Composable
private fun ControlCard(
    title: String,
    caption: String,
    @DrawableRes icon: Int,
    gradient: List<Color>,
    highlighted: Boolean,
    titleSize: TextUnit,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val interaction = remember { MutableInteractionSource() }
    val shape = RoundedCornerShape(26.dp)
    val glow by animateFloatAsState(if (highlighted) 1f else 0.55f, label = "card-glow")
    Box(
        modifier = modifier
            .clip(shape)
            .background(Brush.linearGradient(listOf(Color(0xFF13131F), Color(0xFF0B0B13))))
            .border(
                width = if (highlighted) 1.2.dp else 1.dp,
                brush = if (highlighted) {
                    Brush.linearGradient(gradient.map { it.copy(alpha = 0.78f) })
                } else {
                    Brush.linearGradient(listOf(Color(0x2AFFFFFF), Color(0x07FFFFFF)))
                },
                shape = shape,
            )
            .bounceClick(interaction, onClick = onClick),
    ) {
        Canvas(Modifier.matchParentSize()) {
            drawRect(
                brush = Brush.radialGradient(
                    colors = listOf(gradient[0].copy(alpha = 0.26f * glow), Color.Transparent),
                    center = Offset(size.width * 1.02f, size.height * -0.02f),
                    radius = size.width * 1.05f,
                )
            )
            drawRect(
                brush = Brush.radialGradient(
                    colors = listOf(gradient.last().copy(alpha = 0.10f * glow), Color.Transparent),
                    center = Offset(size.width * 0.05f, size.height * 1.05f),
                    radius = size.width * 0.9f,
                )
            )
        }
        Icon(
            painterResource(icon),
            contentDescription = null,
            tint = Color.White.copy(alpha = if (highlighted) 0.075f else 0.048f),
            modifier = Modifier
                .align(Alignment.CenterEnd)
                .offset(x = 28.dp, y = 2.dp)
                .size(116.dp)
                .rotate(-14f),
        )
        Column(
            modifier = Modifier.fillMaxSize().padding(horizontal = 15.dp, vertical = 13.dp),
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            Box(
                modifier = Modifier
                    .size(46.dp)
                    .clip(RoundedCornerShape(16.dp))
                    .background(Brush.linearGradient(gradient)),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    painterResource(icon),
                    contentDescription = null,
                    tint = Color(0xFF07070E),
                    modifier = Modifier.size(24.dp),
                )
            }
            Column {
                Text(
                    text = title,
                    style = BbdTypography.titleLarge.copy(fontSize = titleSize, lineHeight = (titleSize.value * 1.18f).sp, letterSpacing = (-0.3).sp),
                    color = BbdColors.TextPrimary,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(4.dp))
                Row(verticalAlignment = Alignment.Top) {
                    if (highlighted) {
                        StatusDot(color = gradient.first(), size = 8.dp, pulsing = true, modifier = Modifier.padding(top = 3.dp))
                        Spacer(Modifier.width(5.dp))
                    }
                    Text(
                        text = caption,
                        style = BbdTypography.labelMedium.copy(fontSize = 11.5.sp, lineHeight = 14.sp, fontWeight = FontWeight.Medium),
                        color = if (highlighted) gradient.first().copy(alpha = 0.95f).lighten() else BbdColors.TextSecondary,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }
    }
}

private fun Color.lighten(): Color {
    return Color(
        red = red + (1f - red) * 0.35f,
        green = green + (1f - green) * 0.35f,
        blue = blue + (1f - blue) * 0.35f,
        alpha = alpha,
    )
}

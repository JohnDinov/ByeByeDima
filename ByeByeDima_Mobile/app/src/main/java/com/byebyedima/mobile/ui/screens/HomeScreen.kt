package com.byebyedima.mobile.ui.screens

import androidx.annotation.DrawableRes
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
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
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathOperation
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.byebyedima.mobile.BuildConfig
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.formatCompactDuration
import com.byebyedima.mobile.core.greetingForHour
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.UpdateBadge
import com.byebyedima.mobile.ui.components.AccentIconTile
import com.byebyedima.mobile.ui.components.NightBackground
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.NightTag
import com.byebyedima.mobile.ui.components.Reveal
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.components.bounceClick
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdMono
import com.byebyedima.mobile.ui.theme.BbdTypography
import java.util.Calendar
import java.util.Locale
import kotlin.math.cos
import kotlin.math.sin

/** Home: editorial night-desk bento with a live sleep dial and five controls. */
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
    onOpenScreamer: () -> Unit,
    onOpenScreenTime: () -> Unit,
    onOpenChat: () -> Unit,
    onOpenUpdate: () -> Unit,
) {
    val calendar = remember { Calendar.getInstance() }
    val greeting = greetingForHour(calendar.get(Calendar.HOUR_OF_DAY))
    val dateLine = remember {
        java.text.SimpleDateFormat("d MMMM", Locale("ru")).format(calendar.time).replace(".", "")
    }

    NightBackground(modifier = Modifier.fillMaxSize(), accent = BbdColors.Amber) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .statusBarsPadding()
                .navigationBarsPadding()
                .padding(horizontal = 18.dp),
        ) {
            Spacer(Modifier.height(8.dp))
            Reveal(index = 0) {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                    ConnectionPill(state = connState, onClick = onOpenConnect, modifier = Modifier.weight(1f, fill = false))
                    Spacer(Modifier.weight(0.001f))
                    Text(
                        text = "v${BuildConfig.VERSION_NAME}",
                        style = BbdTypography.labelSmall.copy(fontFamily = BbdMono),
                        color = BbdColors.Dim,
                    )
                }
            }
            Spacer(Modifier.height(20.dp))
            Reveal(index = 1) {
                Column {
                    Text(
                        text = buildAnnotatedString {
                            append(greeting.trimEnd('.'))
                            withStyle(SpanStyle(color = BbdColors.Amber)) { append(".") }
                        },
                        style = BbdTypography.displayMedium.copy(fontSize = 45.sp, lineHeight = 47.sp),
                        color = BbdColors.Ivory,
                    )
                    Spacer(Modifier.height(7.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(dateLine, style = BbdTypography.labelMedium.copy(fontFamily = BbdMono), color = BbdColors.Muted)
                        Spacer(Modifier.width(8.dp))
                        Box(Modifier.size(3.dp).clip(RoundedCornerShape(50)).background(BbdColors.Dim))
                        Spacer(Modifier.width(8.dp))
                        Text(
                            text = when {
                                connState.status == ConnectionStatus.CONNECTED && connState.pcLocked -> "ПК заблокирован"
                                connState.status == ConnectionStatus.CONNECTED -> "ПК на связи"
                                connState.status == ConnectionStatus.CONNECTING -> "Подключение…"
                                connState.status == ConnectionStatus.OFFLINE && connState.authLost -> "Нужно подключение"
                                connState.status == ConnectionStatus.OFFLINE -> "ПК офлайн"
                                else -> "ПК не подключён"
                            },
                            style = BbdTypography.labelMedium,
                            color = when {
                                connState.status == ConnectionStatus.CONNECTED && connState.pcLocked -> BbdColors.Amber
                                connState.status == ConnectionStatus.CONNECTED -> BbdColors.Mint
                                else -> BbdColors.Muted
                            },
                        )
                    }
                }
            }
            Spacer(Modifier.height(18.dp))

            Reveal(index = 2) {
                SleepHeroCard(
                    locked = connState.status == ConnectionStatus.CONNECTED && connState.pcLocked,
                    onClick = onOpenSleep,
                )
            }
            Spacer(Modifier.height(10.dp))

            Reveal(index = 3) {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ControlCard(
                        title = "Заморозить",
                        caption = if (connState.frozenCount > 0) "Заморожено ${connState.frozenCount}" else "Приложения",
                        icon = R.drawable.ic_snowflake,
                        accent = BbdColors.Sky,
                        index = "02",
                        highlighted = connState.frozenCount > 0,
                        compact = true,
                        onClick = onOpenFreeze,
                        modifier = Modifier.weight(1f),
                    )
                    ControlCard(
                        title = "Играть",
                        caption = if (connState.playActive) "Запущен" else "Roblox",
                        icon = R.drawable.ic_gamepad,
                        accent = BbdColors.Coral,
                        index = "03",
                        highlighted = connState.playActive,
                        compact = true,
                        onClick = onPlay,
                        modifier = Modifier.weight(1f),
                    )
                    ControlCard(
                        title = "Скример",
                        caption = "12 видов",
                        icon = R.drawable.ic_screamer,
                        accent = BbdColors.Blood,
                        index = "04",
                        highlighted = false,
                        compact = true,
                        onClick = onOpenScreamer,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
            Spacer(Modifier.height(10.dp))

            Reveal(index = 4) {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    ControlCard(
                        title = "Экранное время",
                        caption = todayScreenTime?.let { "Сегодня ${formatCompactDuration(it)}" } ?: "Активность и графики",
                        icon = R.drawable.ic_chart,
                        accent = BbdColors.Gold,
                        index = "05",
                        highlighted = (todayScreenTime ?: 0L) > 0L,
                        onClick = onOpenScreenTime,
                        modifier = Modifier.weight(1f),
                    )
                    ControlCard(
                        title = "Чат",
                        caption = if (!lastChatText.isNullOrBlank()) "«${lastChatText.take(26)}»" else "Текст · стикеры · фото",
                        icon = R.drawable.ic_chat,
                        accent = BbdColors.AmberHi,
                        index = "06",
                        highlighted = !lastChatText.isNullOrBlank(),
                        onClick = onOpenChat,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
            Spacer(Modifier.height(10.dp))

            Reveal(index = 5) {
                UpdateRow(badge = updateBadge, onClick = onOpenUpdate)
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun ConnectionPill(
    state: ConnectionUiState,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val interaction = remember { MutableInteractionSource() }
    val dotColor = when (state.status) {
        ConnectionStatus.CONNECTED -> if (state.pcLocked) BbdColors.Amber else BbdColors.Mint
        ConnectionStatus.CONNECTING -> BbdColors.Amber
        ConnectionStatus.OFFLINE -> if (state.authLost) BbdColors.Amber else BbdColors.Coral
        ConnectionStatus.NOT_CONFIGURED -> BbdColors.Sky
    }
    val title = when (state.status) {
        ConnectionStatus.CONNECTED -> state.pcName ?: "Компьютер"
        ConnectionStatus.CONNECTING -> state.pcName ?: "Подключение…"
        ConnectionStatus.OFFLINE -> state.pcName ?: "Компьютер офлайн"
        ConnectionStatus.NOT_CONFIGURED -> "Подключить компьютер"
    }
    val subtitle = when (state.status) {
        ConnectionStatus.CONNECTED -> "на связи" + (state.pcVersion?.takeIf { it.isNotBlank() }?.let { " · v$it" } ?: "")
        ConnectionStatus.CONNECTING -> "подключение…"
        ConnectionStatus.OFFLINE -> if (state.authLost) "нужно подключение" else "нажмите, чтобы повторить"
        ConnectionStatus.NOT_CONFIGURED -> "автопоиск в Wi-Fi"
    }
    val shape = RoundedCornerShape(14.dp)
    Row(
        modifier = modifier
            .clip(shape)
            .background(Color(0xFF101927).copy(alpha = 0.74f))
            .border(1.dp, BbdColors.Line, shape)
            .bounceClick(interaction) { onClick() }
            .padding(start = 8.dp, end = 6.dp, top = 7.dp, bottom = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        StatusDot(
            color = dotColor,
            size = 7.dp,
            pulsing = state.status == ConnectionStatus.CONNECTING || state.status == ConnectionStatus.OFFLINE || state.status == ConnectionStatus.NOT_CONFIGURED,
        )
        Spacer(Modifier.width(4.dp))
        Column(modifier = Modifier.weight(1f, fill = false)) {
            Text(
                text = title,
                style = BbdTypography.titleSmall.copy(fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold),
                color = BbdColors.Ivory,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = subtitle,
                style = BbdTypography.labelSmall.copy(fontSize = 10.5.sp),
                color = BbdColors.Muted,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(Modifier.width(4.dp))
        Icon(
            painterResource(R.drawable.ic_chevron),
            contentDescription = null,
            tint = BbdColors.Dim,
            modifier = Modifier.size(16.dp),
        )
    }
}

@Composable
private fun SleepHeroCard(locked: Boolean, onClick: () -> Unit) {
    val interaction = remember { MutableInteractionSource() }
    val accent by animateColorAsState(if (locked) BbdColors.Amber else BbdColors.Amber.copy(alpha = 0.55f), label = "hero-accent")
    NightPanel(
        modifier = Modifier
            .fillMaxWidth()
            .height(148.dp)
            .bounceClick(interaction, onClick = onClick),
        shape = RoundedCornerShape(28.dp),
        accent = accent,
    ) {
        Row(
            modifier = Modifier.fillMaxSize().padding(start = 18.dp, end = 8.dp, top = 14.dp, bottom = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    AccentIconTile(icon = R.drawable.ic_moon, accent = BbdColors.Amber, size = 38.dp, iconSize = 19.dp)
                    Spacer(Modifier.width(9.dp))
                    if (locked) {
                        NightTag("идёт блокировка", BbdColors.Amber)
                    } else {
                        Text("01", style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Dim)
                    }
                }
                Spacer(Modifier.weight(1f))
                Text("Сон", style = BbdTypography.headlineLarge.copy(fontSize = 37.sp, lineHeight = 39.sp), color = BbdColors.Ivory)
                Spacer(Modifier.height(2.dp))
                Text(
                    text = if (locked) "ПК заблокирован · идёт сон" else "ByeByeDima Lock",
                    style = BbdTypography.labelMedium,
                    color = if (locked) BbdColors.Amber else BbdColors.Muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.width(8.dp))
            SleepDial(locked = locked, modifier = Modifier.size(112.dp))
        }
    }
}

/** Slow orbital night dial: tick ring, amber sweep arc and a drifting moon. */
@Composable
private fun SleepDial(locked: Boolean, modifier: Modifier = Modifier) {
    val transition = rememberInfiniteTransition(label = "sleep-dial")
    val spin by transition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(tween(if (locked) 9000 else 16000, easing = LinearEasing), RepeatMode.Restart),
        label = "dial-spin",
    )
    val breathe by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(2600, easing = LinearEasing), RepeatMode.Reverse),
        label = "dial-breathe",
    )
    Canvas(modifier = modifier) {
        val c = Offset(size.width / 2f, size.height / 2f)
        val r = size.minDimension * 0.42f
        // Soft inner lamp pool.
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(BbdColors.Amber.copy(alpha = (if (locked) 0.17f else 0.10f) + 0.04f * breathe), Color.Transparent),
                center = c,
                radius = r * 1.15f,
            ),
            radius = r * 1.15f,
        )
        drawCircle(BbdColors.Line.copy(alpha = 0.75f), radius = r, center = c, style = Stroke(1.4f * density))
        // 36 tick marks; every third is major.
        for (i in 0 until 36) {
            val a = Math.toRadians(i * 10.0 - 90.0)
            val major = i % 3 == 0
            val inner = r - (if (major) 7f else 4f) * density
            val p1 = Offset(c.x + cos(a).toFloat() * inner, c.y + sin(a).toFloat() * inner)
            val p2 = Offset(c.x + cos(a).toFloat() * (r - 1.5f * density), c.y + sin(a).toFloat() * (r - 1.5f * density))
            drawLine(
                color = if (major) BbdColors.Muted.copy(alpha = 0.65f) else BbdColors.Dim.copy(alpha = 0.55f),
                start = p1,
                end = p2,
                strokeWidth = (if (major) 1.6f else 1f) * density,
            )
        }
        // Amber sweep arc (from top, clockwise), length breathes slightly.
        val sweep = if (locked) 250f else 128f + 18f * breathe
        drawArc(
            color = BbdColors.Amber,
            startAngle = -90f + spin * 0.18f,
            sweepAngle = sweep,
            useCenter = false,
            topLeft = Offset(c.x - r * 0.80f, c.y - r * 0.80f),
            size = Size(r * 1.6f, r * 1.6f),
            style = Stroke(width = 2.4f * density, cap = androidx.compose.ui.graphics.StrokeCap.Round),
        )
        // Orbiting little star.
        rotate(spin, pivot = c) {
            drawCircle(BbdColors.AmberHi, radius = 2.6f * density, center = Offset(c.x, c.y - r * 0.80f))
        }
        // Crescent moon centre.
        val mr = size.minDimension * 0.155f
        val outer = Path().apply { addOval(androidx.compose.ui.geometry.Rect(c.x - mr, c.y - mr, c.x + mr, c.y + mr)) }
        val cut = Path().apply {
            addOval(androidx.compose.ui.geometry.Rect(c.x - mr + mr * 0.62f, c.y - mr - mr * 0.34f, c.x - mr + mr * 0.62f + mr * 1.72f, c.y - mr - mr * 0.34f + mr * 1.72f))
        }
        val crescent = Path().apply { op(outer, cut, PathOperation.Difference) }
        drawPath(crescent, BbdColors.Ivory)
        // A few tiny stars around.
        drawCircle(BbdColors.Ivory.copy(alpha = 0.55f), radius = 1.1f * density, center = Offset(c.x + r * 0.42f, c.y - r * 0.46f))
        drawCircle(BbdColors.Mint.copy(alpha = 0.7f), radius = 1.2f * density, center = Offset(c.x - r * 0.50f, c.y + r * 0.38f))
    }
}

@Composable
private fun ControlCard(
    title: String,
    caption: String,
    @DrawableRes icon: Int,
    accent: Color,
    index: String,
    highlighted: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    height: Dp = 134.dp,
    compact: Boolean = false,
) {
    val interaction = remember { MutableInteractionSource() }
    NightPanel(
        modifier = modifier
            .height(height)
            .bounceClick(interaction, onClick = onClick),
        shape = RoundedCornerShape(if (compact) 21.dp else 24.dp),
        accent = if (highlighted) accent else null,
    ) {
        Column(
            modifier = Modifier.fillMaxSize().padding(horizontal = if (compact) 10.dp else 14.dp, vertical = if (compact) 11.dp else 13.dp),
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                AccentIconTile(
                    icon = icon,
                    accent = accent,
                    size = if (compact) 34.dp else 38.dp,
                    iconSize = if (compact) 17.dp else 19.dp,
                )
                Spacer(Modifier.weight(1f))
                Text(
                    index,
                    style = BbdTypography.labelSmall.copy(fontFamily = BbdMono, fontSize = if (compact) 9.5.sp else 11.sp),
                    color = BbdColors.Dim,
                )
            }
            Column {
                Text(
                    text = title,
                    style = BbdTypography.titleMedium.copy(
                        fontSize = if (compact) 13.5.sp else 17.sp,
                        lineHeight = if (compact) 17.sp else 21.sp,
                        fontWeight = FontWeight.Bold,
                        letterSpacing = (-0.25).sp,
                    ),
                    color = BbdColors.Ivory,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(if (compact) 2.dp else 4.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (highlighted) {
                        StatusDot(color = accent, size = 5.5.dp, pulsing = true)
                        Spacer(Modifier.width(2.dp))
                    }
                    Text(
                        text = caption,
                        style = BbdTypography.labelSmall.copy(
                            fontSize = if (compact) 10.5.sp else 11.5.sp,
                            lineHeight = 13.sp,
                            fontWeight = FontWeight.Medium,
                        ),
                        color = if (highlighted) accent else BbdColors.Muted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }
    }
}

@Composable
private fun UpdateRow(badge: UpdateBadge, onClick: () -> Unit) {
    val interaction = remember { MutableInteractionSource() }
    val available = badge.anyAvailable
    NightPanel(
        modifier = Modifier.fillMaxWidth().height(58.dp).bounceClick(interaction, onClick = onClick),
        shape = RoundedCornerShape(18.dp),
        accent = if (available) BbdColors.Mint else null,
    ) {
        Row(
            modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            AccentIconTile(icon = R.drawable.ic_update, accent = BbdColors.Mint, size = 34.dp, iconSize = 17.dp)
            Spacer(Modifier.width(11.dp))
            Column(Modifier.weight(1f)) {
                Text("Обновления", style = BbdTypography.titleSmall.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.Ivory)
                Text(
                    text = if (available) "Есть новая версия" else "v${BuildConfig.VERSION_NAME} · всё актуально",
                    style = BbdTypography.labelSmall.copy(fontSize = 11.sp, fontFamily = if (available) BbdMono else ManropeFamily),
                    color = if (available) BbdColors.Mint else BbdColors.Muted,
                    maxLines = 1,
                )
            }
            if (available) {
                val version = when {
                    badge.mobileAvailable -> badge.mobileVersion
                    badge.pcAvailable -> badge.pcVersion
                    else -> null
                }
                if (version != null) NightTag("v$version", BbdColors.Mint)
                Spacer(Modifier.width(6.dp))
            }
            Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, tint = BbdColors.Dim, modifier = Modifier.size(18.dp))
        }
    }
}

private val ManropeFamily = com.byebyedima.mobile.ui.theme.Manrope

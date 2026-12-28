package com.byebyedima.mobile.ui.components

import androidx.annotation.DrawableRes
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathOperation
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.byebyedima.mobile.R
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.sin
import kotlin.random.Random
import kotlinx.coroutines.delay

// ---------------------------------------------------------------------------
// Night backdrop: ink paper, ledger dot grid, drifting stars, crescent moon,
// a low lamp pool and a cool lift. Shared by every screen.
// ---------------------------------------------------------------------------

private data class NightStar(
    val x: Float,
    val y: Float,
    val radius: Float,
    val phase: Float,
    val speed: Float,
    val cross: Boolean,
)

@Composable
private fun rememberStars(): List<NightStar> = remember {
    val rnd = Random(73)
    List(58) { i ->
        NightStar(
            x = rnd.nextFloat(),
            y = rnd.nextFloat(),
            radius = 0.7f + rnd.nextFloat() * 1.15f,
            phase = rnd.nextFloat() * 6.28f,
            speed = 0.45f + rnd.nextFloat() * 1.1f,
            cross = i % 9 == 0,
        )
    }
}

@Composable
fun NightBackground(
    modifier: Modifier = Modifier,
    accent: Color = BbdColors.Amber,
    showMoon: Boolean = true,
    animated: Boolean = true,
    content: @Composable BoxScope.() -> Unit,
) {
    val transition = rememberInfiniteTransition(label = "night")
    val phase by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(if (animated) 22000 else 4000, easing = LinearEasing), RepeatMode.Restart),
        label = "night-phase",
    )
    val stars = rememberStars()
    Box(modifier = modifier.background(BbdColors.Ink0)) {
        Canvas(Modifier.matchParentSize()) {
            val w = size.width
            val h = size.height
            val p = if (animated) phase else 0.2f
            drawRect(
                brush = Brush.verticalGradient(
                    0f to BbdColors.Ink1,
                    0.45f to BbdColors.Ink0,
                    1f to Color(0xFF04070C),
                )
            )
            // Warm lamp pool low-left, faint sky lift upper-right.
            drawRect(
                brush = Brush.radialGradient(
                    colors = listOf(accent.copy(alpha = 0.12f), accent.copy(alpha = 0.035f), Color.Transparent),
                    center = Offset(w * 0.10f, h * 0.96f),
                    radius = w * 1.05f,
                )
            )
            drawRect(
                brush = Brush.radialGradient(
                    colors = listOf(BbdColors.Sky.copy(alpha = 0.075f), Color.Transparent),
                    center = Offset(w * 0.96f, h * 0.04f),
                    radius = w * 0.85f,
                )
            )
            // Ledger dot grid (very quiet).
            val step = 26.dp.toPx()
            val dot = 1.05.dp.toPx()
            var gy = step * 0.5f
            while (gy < h) {
                var gx = step * 0.5f
                while (gx < w) {
                    drawCircle(BbdColors.Ivory.copy(alpha = 0.032f), radius = dot, center = Offset(gx, gy))
                    gx += step
                }
                gy += step
            }
            // Drifting stars, each on its own slow sine.
            stars.forEachIndexed { index, s ->
                val wave = 0.5f + 0.5f * sin(s.phase + p * 6.283185f * s.speed)
                val twinkle = 0.22f + 0.55f * wave
                val driftX = sin(p * 6.283185f + s.phase * 0.7f) * (5f + (index % 5) * 1.5f) * density
                val driftY = cos(p * 6.283185f * 0.6f + s.phase) * 4f * density
                val cx = s.x * w + driftX
                val cy = s.y * h + driftY
                val tint = if (index % 7 == 0) BbdColors.Amber else BbdColors.Ivory
                if (s.cross) {
                    val arm = (3.2f + s.radius) * density
                    drawLine(tint.copy(alpha = twinkle * 0.8f), Offset(cx - arm, cy), Offset(cx + arm, cy), strokeWidth = 1f * density)
                    drawLine(tint.copy(alpha = twinkle * 0.8f), Offset(cx, cy - arm), Offset(cx, cy + arm), strokeWidth = 1f * density)
                } else {
                    drawCircle(tint.copy(alpha = twinkle), radius = s.radius * density, center = Offset(cx, cy))
                }
            }
            // Vignette for depth.
            drawRect(
                brush = Brush.radialGradient(
                    colors = listOf(Color.Transparent, Color.Transparent, Color(0xB305080E)),
                    center = Offset(w * 0.5f, h * 0.42f),
                    radius = max(w, h) * 0.86f,
                )
            )
            // Floating crescent moon with a slow turning orbit arc.
            if (showMoon) {
                val mx = w * 0.855f
                val my = h * 0.062f + sin(p * 6.283185f) * 3.dp.toPx()
                val r = 10.5.dp.toPx()
                val outer = Path().apply { addOval(Rect(Offset(mx - r, my - r), r * 2f)) }
                val cut = Path().apply { addOval(Rect(Offset(mx - r + r * 0.62f, my - r - r * 0.36f), r * 1.72f)) }
                val crescent = Path().apply { op(outer, cut, PathOperation.Difference) }
                drawPath(crescent, BbdColors.Ivory.copy(alpha = 0.88f))
                drawCircle(BbdColors.Amber.copy(alpha = 0.55f), radius = 1.6.dp.toPx(), center = Offset(mx - r * 0.35f, my + r * 0.1f))
                val orbitR = 21.dp.toPx()
                val start = (p * 360f) % 360f
                drawArc(
                    color = BbdColors.Amber.copy(alpha = 0.25f),
                    startAngle = start,
                    sweepAngle = 76f,
                    useCenter = false,
                    topLeft = Offset(mx - orbitR, my - orbitR),
                    size = Size(orbitR * 2f, orbitR * 2f),
                    style = Stroke(width = 1.dp.toPx()),
                )
                drawArc(
                    color = BbdColors.Ivory.copy(alpha = 0.13f),
                    startAngle = start + 180f,
                    sweepAngle = 40f,
                    useCenter = false,
                    topLeft = Offset(mx - orbitR, my - orbitR),
                    size = Size(orbitR * 2f, orbitR * 2f),
                    style = Stroke(width = 1.dp.toPx()),
                )
            }
        }
        content()
    }
}

/** Legacy alias so older call sites keep compiling while they migrate. */
@Composable
fun AmbientBackground(
    modifier: Modifier = Modifier,
    accentA: Color = BbdColors.Amber,
    accentB: Color = BbdColors.Sky,
    accentC: Color? = null,
    animated: Boolean = true,
    content: @Composable BoxScope.() -> Unit,
) {
    NightBackground(modifier = modifier, accent = accentA, animated = animated, content = content)
}

// ---------------------------------------------------------------------------
// Motion + surfaces
// ---------------------------------------------------------------------------

@Composable
fun Modifier.bounceClick(interactionSource: MutableInteractionSource, enabled: Boolean = true, onClick: () -> Unit): Modifier {
    val pressed by interactionSource.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (pressed && enabled) 0.965f else 1f,
        animationSpec = spring(dampingRatio = 0.52f, stiffness = 720f),
        label = "press-scale",
    )
    return this
        .graphicsLayer {
            scaleX = scale
            scaleY = scale
            transformOrigin = TransformOrigin.Center
            alpha = if (enabled) 1f else 0.42f
        }
        .clickable(interactionSource = interactionSource, indication = null, enabled = enabled, onClick = onClick)
}

/** Staggered first-appearance: fade, rise and a tiny settle. */
@Composable
fun Reveal(
    index: Int = 0,
    modifier: Modifier = Modifier,
    distance: Dp = 22.dp,
    content: @Composable () -> Unit,
) {
    var shown by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        delay((index.coerceIn(0, 8) * 55).toLong())
        shown = true
    }
    val t by animateFloatAsState(
        targetValue = if (shown) 1f else 0f,
        animationSpec = spring(dampingRatio = 0.82f, stiffness = 300f),
        label = "reveal",
    )
    Box(
        modifier = modifier.graphicsLayer {
            alpha = t.coerceIn(0f, 1f)
            translationY = (1f - t) * distance.toPx()
            val s = 0.965f + 0.035f * t
            scaleX = s
            scaleY = s
            transformOrigin = TransformOrigin(0.5f, 0.3f)
        }
    ) {
        content()
    }
}

@Composable
fun NightPanel(
    modifier: Modifier = Modifier,
    shape: RoundedCornerShape = RoundedCornerShape(26.dp),
    accent: Color? = null,
    content: @Composable BoxScope.() -> Unit,
) {
    Box(
        modifier = modifier
            .clip(shape)
            .background(Brush.verticalGradient(listOf(Color(0xFF141E2D), BbdColors.Ink2)))
            .border(
                width = 1.dp,
                brush = Brush.verticalGradient(listOf(BbdColors.Ivory.copy(alpha = 0.11f), BbdColors.Line.copy(alpha = 0.55f))),
                shape = shape,
            ),
    ) {
        if (accent != null) {
            Box(
                modifier = Modifier
                    .align(Alignment.TopStart)
                    .padding(start = 22.dp, top = 1.dp)
                    .width(38.dp)
                    .height(2.dp)
                    .clip(RoundedCornerShape(50))
                    .background(accent.copy(alpha = 0.85f))
            )
        }
        content()
    }
}

@Composable
fun GlassSurface(
    modifier: Modifier = Modifier,
    shape: RoundedCornerShape = RoundedCornerShape(26.dp),
    background: Brush = Brush.verticalGradient(listOf(Color(0xFF141E2D), BbdColors.Ink2)),
    borderBrush: Brush = Brush.verticalGradient(listOf(BbdColors.Ivory.copy(alpha = 0.11f), BbdColors.Line.copy(alpha = 0.55f))),
    borderWidth: Dp = 1.dp,
    content: @Composable BoxScope.() -> Unit,
) {
    Box(
        modifier = modifier
            .clip(shape)
            .background(background)
            .border(borderWidth, borderBrush, shape),
        content = content,
    )
}

@Composable
fun NightTag(
    text: String,
    color: Color = BbdColors.Amber,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(9.dp))
            .background(color.copy(alpha = 0.13f))
            .border(1.dp, color.copy(alpha = 0.30f), RoundedCornerShape(9.dp))
            .padding(horizontal = 8.dp, vertical = 4.dp),
    ) {
        Text(
            text = text,
            style = BbdTypography.labelSmall.copy(fontWeight = FontWeight.SemiBold, fontSize = 11.sp, letterSpacing = 0.1.sp),
            color = color,
            maxLines = 1,
        )
    }
}

@Composable
fun AccentIconTile(
    @DrawableRes icon: Int,
    accent: Color,
    modifier: Modifier = Modifier,
    size: Dp = 44.dp,
    iconSize: Dp = 22.dp,
) {
    Box(
        modifier = modifier
            .size(size)
            .clip(RoundedCornerShape(size * 0.32f))
            .background(Brush.verticalGradient(listOf(accent, accent.copy(alpha = 0.78f))))
            .border(1.dp, BbdColors.Ivory.copy(alpha = 0.22f), RoundedCornerShape(size * 0.32f)),
        contentAlignment = Alignment.Center,
    ) {
        Icon(painterResource(icon), contentDescription = null, tint = BbdColors.Ink0, modifier = Modifier.size(iconSize))
    }
}

@Composable
fun GradientButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    gradient: List<Color> = BbdColors.GradUpdate,
    enabled: Boolean = true,
    loading: Boolean = false,
    @DrawableRes icon: Int? = null,
    height: Dp = 56.dp,
    contentColor: Color = BbdColors.Ink0,
) {
    val shape = RoundedCornerShape(18.dp)
    val interaction = remember { MutableInteractionSource() }
    val colors = if (enabled) gradient else gradient.map { it.copy(alpha = 0.32f) }
    Box(
        modifier = modifier
            .height(height)
            .shadow(if (enabled) 12.dp else 0.dp, shape, clip = false, ambientColor = Color.Black, spotColor = Color.Black)
            .clip(shape)
            .background(Brush.verticalGradient(colors))
            .border(1.dp, Brush.verticalGradient(listOf(BbdColors.Ivory.copy(alpha = 0.34f), Color.Transparent)), shape)
            .bounceClick(interaction, enabled = enabled && !loading) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.Center) {
            if (loading) {
                CircularProgressIndicator(
                    color = contentColor,
                    strokeWidth = 2.4.dp,
                    modifier = Modifier.size(19.dp),
                )
                Spacer(Modifier.width(10.dp))
            } else if (icon != null) {
                Icon(painterResource(icon), contentDescription = null, tint = contentColor, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(9.dp))
            }
            Text(
                text = text,
                style = BbdTypography.labelLarge.copy(fontSize = 15.5.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.sp),
                color = if (enabled) contentColor else contentColor.copy(alpha = 0.7f),
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
fun GhostButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    @DrawableRes icon: Int? = null,
    contentColor: Color = BbdColors.Ivory,
    height: Dp = 52.dp,
) {
    val shape = RoundedCornerShape(16.dp)
    val interaction = remember { MutableInteractionSource() }
    val isAccent = contentColor != BbdColors.Ivory && contentColor != BbdColors.TextPrimary
    val borderColor = if (isAccent) contentColor.copy(alpha = 0.32f) else BbdColors.Line
    Box(
        modifier = modifier
            .height(height)
            .clip(shape)
            .background(if (isAccent) contentColor.copy(alpha = 0.075f) else Color(0xFF101927).copy(alpha = 0.72f))
            .border(1.dp, borderColor, shape)
            .bounceClick(interaction, enabled = enabled) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.Center) {
            if (icon != null) {
                Icon(painterResource(icon), contentDescription = null, tint = contentColor, modifier = Modifier.size(19.dp))
                Spacer(Modifier.width(8.dp))
            }
            Text(text, style = BbdTypography.labelLarge.copy(fontSize = 15.sp), color = contentColor, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
fun IconCircleButton(
    @DrawableRes icon: Int,
    contentDescription: String?,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    size: Dp = 42.dp,
    enabled: Boolean = true,
    tint: Color = BbdColors.Ivory,
) {
    val interaction = remember { MutableInteractionSource() }
    val shape = RoundedCornerShape(14.dp)
    Box(
        modifier = modifier
            .size(size)
            .clip(shape)
            .background(Color(0xFF101927).copy(alpha = 0.78f))
            .border(1.dp, BbdColors.Line, shape)
            .bounceClick(interaction, enabled = enabled) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        Icon(painterResource(icon), contentDescription = contentDescription, tint = tint, modifier = Modifier.size(size * 0.5f))
    }
}

@Composable
fun ScreenHeader(
    title: String,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
    trailing: @Composable RowScope.() -> Unit = {},
) {
    val longTitle = title.length > 11
    Row(
        modifier = modifier.fillMaxWidth().padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconCircleButton(icon = R.drawable.ic_back, contentDescription = "Назад", onClick = onBack)
        Spacer(Modifier.width(10.dp))
        Text(
            title,
            style = BbdTypography.headlineLarge.copy(
                fontSize = if (longTitle) 28.sp else 38.sp,
                lineHeight = if (longTitle) 32.sp else 40.sp,
            ),
            color = BbdColors.Ivory,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        trailing()
    }
}

@Composable
fun StatusDot(color: Color, modifier: Modifier = Modifier, size: Dp = 8.dp, pulsing: Boolean = false) {
    val transition = rememberInfiniteTransition(label = "dot")
    val pulse by transition.animateFloat(
        initialValue = 0.2f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1400, easing = LinearEasing), RepeatMode.Reverse),
        label = "dot-pulse",
    )
    val alpha = if (pulsing) pulse else 1f
    Box(modifier = modifier.size(size * 1.8f), contentAlignment = Alignment.Center) {
        if (pulsing) {
            Canvas(Modifier.matchParentSize()) {
                drawCircle(color = color.copy(alpha = 0.22f * pulse), radius = this.size.minDimension * 0.48f)
                drawCircle(color = color.copy(alpha = 0.14f * (1f - pulse)), radius = this.size.minDimension * (0.22f + 0.26f * pulse), style = Stroke(1.dp.toPx()))
            }
        }
        Canvas(Modifier.size(size)) {
            drawCircle(color = color.copy(alpha = if (pulsing) 0.55f + 0.45f * pulse else alpha))
        }
    }
}

/** Kept for legacy call sites; renders solid ivory rather than gradient text. */
@Composable
fun GradientText(
    text: String,
    style: TextStyle,
    brush: Brush,
    modifier: Modifier = Modifier,
    textAlign: TextAlign? = null,
    maxLines: Int = 2,
) {
    Text(
        text = text,
        modifier = modifier,
        style = style.copy(color = BbdColors.Ivory),
        textAlign = textAlign,
        maxLines = maxLines,
    )
}

@Composable
fun InlineError(text: String, modifier: Modifier = Modifier) {
    Row(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(BbdColors.Coral.copy(alpha = 0.10f))
            .border(1.dp, BbdColors.Coral.copy(alpha = 0.28f), RoundedCornerShape(16.dp)),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier
                .padding(vertical = 10.dp)
                .width(3.dp)
                .height(22.dp)
                .clip(RoundedCornerShape(50))
                .background(BbdColors.Coral)
        )
        Icon(
            painterResource(R.drawable.ic_error),
            contentDescription = null,
            tint = BbdColors.Coral,
            modifier = Modifier.padding(start = 10.dp, end = 8.dp).size(17.dp),
        )
        Text(
            text,
            style = BbdTypography.bodySmall.copy(fontWeight = FontWeight.Medium),
            color = Color(0xFFFFD3CC),
            modifier = Modifier.padding(end = 12.dp, top = 10.dp, bottom = 10.dp),
        )
    }
}

@Composable
fun EmptyState(
    @DrawableRes icon: Int,
    title: String,
    subtitle: String? = null,
    modifier: Modifier = Modifier,
    accent: Color = BbdColors.Amber,
) {
    Column(
        modifier = modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            Modifier
                .size(72.dp)
                .clip(RoundedCornerShape(24.dp))
                .background(Brush.verticalGradient(listOf(Color(0xFF162233), BbdColors.Ink2)))
                .border(1.dp, BbdColors.Line, RoundedCornerShape(24.dp)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(painterResource(icon), contentDescription = null, tint = accent, modifier = Modifier.size(30.dp))
        }
        Spacer(Modifier.height(16.dp))
        Text(title, style = BbdTypography.titleMedium, color = BbdColors.Ivory, textAlign = TextAlign.Center)
        if (subtitle != null) {
            Spacer(Modifier.height(6.dp))
            Text(
                subtitle,
                style = BbdTypography.bodySmall.copy(lineHeight = 18.sp),
                color = BbdColors.Muted,
                textAlign = TextAlign.Center,
                modifier = Modifier.width(280.dp),
            )
        }
    }
}

@Composable
fun SectionLabel(text: String, modifier: Modifier = Modifier) {
    Text(
        text = text,
        modifier = modifier,
        style = BbdTypography.labelMedium.copy(letterSpacing = 0.1.sp, fontWeight = FontWeight.SemiBold),
        color = BbdColors.Muted,
    )
}

@Composable
fun BbdProgress(
    progress: Float,
    color: Color = BbdColors.Amber,
    modifier: Modifier = Modifier,
    height: Dp = 6.dp,
) {
    val animated by animateFloatAsState(progress.coerceIn(0f, 1f), animationSpec = tween(420), label = "progress")
    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(height)
            .clip(RoundedCornerShape(50))
            .background(BbdColors.Ink0.copy(alpha = 0.65f))
            .border(1.dp, BbdColors.Line.copy(alpha = 0.6f), RoundedCornerShape(50)),
    ) {
        Box(
            modifier = Modifier
                .fillMaxHeight()
                .fillMaxWidth(animated.coerceAtLeast(0.015f))
                .clip(RoundedCornerShape(50))
                .background(Brush.horizontalGradient(listOf(color.copy(alpha = 0.72f), color))),
        )
    }
}

@Composable
fun bbdFieldColors(accent: Color = BbdColors.Amber) = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = accent,
    unfocusedBorderColor = BbdColors.Line,
    focusedTextColor = BbdColors.Ivory,
    unfocusedTextColor = BbdColors.Ivory,
    cursorColor = accent,
    focusedContainerColor = Color(0xFF101A29),
    unfocusedContainerColor = Color(0xFF0D1624),
    focusedLabelColor = accent,
    unfocusedLabelColor = BbdColors.Muted,
    focusedPlaceholderColor = BbdColors.Dim,
    unfocusedPlaceholderColor = BbdColors.Dim,
    errorBorderColor = BbdColors.Coral,
    errorLabelColor = BbdColors.Coral,
    focusedLeadingIconColor = accent,
    unfocusedLeadingIconColor = BbdColors.Muted,
    focusedTrailingIconColor = BbdColors.Muted,
    unfocusedTrailingIconColor = BbdColors.Muted,
)

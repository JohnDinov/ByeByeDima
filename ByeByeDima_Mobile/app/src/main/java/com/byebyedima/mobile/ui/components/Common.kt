package com.byebyedima.mobile.ui.components

import androidx.annotation.DrawableRes
import androidx.compose.animation.AnimatedVisibility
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
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.TransformOrigin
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

/** Soft animated ambient glows over a black background. */
@Composable
fun AmbientBackground(
    modifier: Modifier = Modifier,
    accentA: Color = Color(0xFF6D4DFF),
    accentB: Color = Color(0xFF0EA5E9),
    accentC: Color? = Color(0xFFFB4C8A),
    animated: Boolean = true,
    content: @Composable BoxScope.() -> Unit,
) {
    val transition = rememberInfiniteTransition(label = "ambient")
    val phase by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(if (animated) 16000 else 1000, easing = LinearEasing),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "ambient-phase",
    )
    Box(modifier = modifier.background(BbdColors.Bg)) {
        Canvas(Modifier.matchParentSize()) {
            val w = size.width
            val h = size.height
            val p = if (animated) phase else 0.35f
            drawRect(
                brush = Brush.radialGradient(
                    colors = listOf(accentA.copy(alpha = 0.22f), accentA.copy(alpha = 0.06f), Color.Transparent),
                    center = Offset(w * (0.10f + 0.10f * p), h * (0.06f + 0.04f * p)),
                    radius = w * 0.95f,
                )
            )
            drawRect(
                brush = Brush.radialGradient(
                    colors = listOf(accentB.copy(alpha = 0.15f), Color.Transparent),
                    center = Offset(w * (0.95f - 0.12f * p), h * (0.48f + 0.08f * p)),
                    radius = w * 0.85f,
                )
            )
            if (accentC != null) {
                drawRect(
                    brush = Brush.radialGradient(
                        colors = listOf(accentC.copy(alpha = 0.11f), Color.Transparent),
                        center = Offset(w * (0.30f + 0.25f * p), h * (0.97f - 0.04f * p)),
                        radius = w * 0.80f,
                    )
                )
            }
        }
        content()
    }
}

@Composable
fun Modifier.bounceClick(interactionSource: MutableInteractionSource, enabled: Boolean = true, onClick: () -> Unit): Modifier {
    val pressed by interactionSource.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (pressed && enabled) 0.965f else 1f,
        animationSpec = spring(dampingRatio = 0.55f, stiffness = 650f),
        label = "bounce-scale",
    )
    return this
        .graphicsLayer {
            scaleX = scale
            scaleY = scale
            transformOrigin = TransformOrigin.Center
            alpha = if (enabled) 1f else 0.55f
        }
        .clickable(interactionSource = interactionSource, indication = null, enabled = enabled, onClick = onClick)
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
    height: Dp = 58.dp,
    contentColor: Color = Color(0xFF07070E),
) {
    val shape = RoundedCornerShape(20.dp)
    val interaction = androidx.compose.runtime.remember { MutableInteractionSource() }
    Box(
        modifier = modifier
            .height(height)
            .clip(shape)
            .background(
                Brush.linearGradient(
                    if (enabled) gradient else gradient.map { it.copy(alpha = 0.28f) }
                )
            )
            .bounceClick(interaction, enabled = enabled && !loading) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.Center) {
            if (loading) {
                CircularProgressIndicator(
                    color = contentColor,
                    strokeWidth = 2.5.dp,
                    modifier = Modifier.size(20.dp),
                )
                Spacer(Modifier.width(10.dp))
            } else if (icon != null) {
                Icon(painterResource(icon), contentDescription = null, tint = contentColor, modifier = Modifier.size(21.dp))
                Spacer(Modifier.width(9.dp))
            }
            Text(
                text = text,
                style = BbdTypography.labelLarge.copy(fontSize = 16.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.sp),
                color = contentColor,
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
    contentColor: Color = BbdColors.TextPrimary,
    height: Dp = 54.dp,
) {
    val shape = RoundedCornerShape(20.dp)
    val interaction = androidx.compose.runtime.remember { MutableInteractionSource() }
    Box(
        modifier = modifier
            .height(height)
            .clip(shape)
            .background(Color(0x0DFFFFFF))
            .border(1.dp, Color(0x1FFFFFFF), shape)
            .bounceClick(interaction, enabled = enabled) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.Center) {
            if (icon != null) {
                Icon(painterResource(icon), contentDescription = null, tint = contentColor, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(8.dp))
            }
            Text(text, style = BbdTypography.labelLarge.copy(fontSize = 15.5.sp), color = contentColor, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
fun GlassSurface(
    modifier: Modifier = Modifier,
    shape: RoundedCornerShape = RoundedCornerShape(24.dp),
    background: Brush = Brush.linearGradient(listOf(Color(0xFF13131F), Color(0xFF0C0C15))),
    borderBrush: Brush = Brush.linearGradient(listOf(Color(0x2EFFFFFF), Color(0x08FFFFFF))),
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
fun IconCircleButton(
    @DrawableRes icon: Int,
    contentDescription: String?,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    size: Dp = 44.dp,
    enabled: Boolean = true,
) {
    val interaction = androidx.compose.runtime.remember { MutableInteractionSource() }
    Box(
        modifier = modifier
            .size(size)
            .clip(CircleShape)
            .background(Color(0x14FFFFFF))
            .border(1.dp, Color(0x1FFFFFFF), CircleShape)
            .bounceClick(interaction, enabled = enabled) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        Icon(painterResource(icon), contentDescription = contentDescription, tint = BbdColors.TextPrimary, modifier = Modifier.size(size * 0.5f))
    }
}

@Composable
fun ScreenHeader(
    title: String,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
    trailing: @Composable RowScope.() -> Unit = {},
) {
    Row(
        modifier = modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconCircleButton(icon = R.drawable.ic_back, contentDescription = "Назад", onClick = onBack)
        Spacer(Modifier.width(14.dp))
        Text(title, style = BbdTypography.headlineMedium, color = BbdColors.TextPrimary, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Spacer(Modifier.weight(1f))
        trailing()
    }
}

@Composable
fun StatusDot(color: Color, modifier: Modifier = Modifier, size: Dp = 9.dp, pulsing: Boolean = false) {
    val transition = rememberInfiniteTransition(label = "dot")
    val pulse by transition.animateFloat(
        initialValue = 0.35f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1100, easing = LinearEasing), RepeatMode.Reverse),
        label = "dot-pulse",
    )
    val alpha = if (pulsing) pulse else 1f
    Box(modifier = modifier.size(size), contentAlignment = Alignment.Center) {
        if (pulsing) {
            Canvas(Modifier.matchParentSize()) {
                drawCircle(color = color.copy(alpha = 0.25f * pulse), radius = this.size.minDimension * 0.95f)
            }
        }
        Canvas(Modifier.size(size * 0.68f)) {
            drawCircle(color = color.copy(alpha = alpha))
        }
    }
}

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
        style = style.copy(brush = brush),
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
            .background(BbdColors.Danger.copy(alpha = 0.12f))
            .border(1.dp, BbdColors.Danger.copy(alpha = 0.35f), RoundedCornerShape(16.dp))
            .padding(horizontal = 14.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(painterResource(R.drawable.ic_error), contentDescription = null, tint = BbdColors.Danger, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(10.dp))
        Text(text, style = BbdTypography.bodySmall, color = Color(0xFFFFC2CC))
    }
}

@Composable
fun EmptyState(
    @DrawableRes icon: Int,
    title: String,
    subtitle: String? = null,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 28.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            Modifier.size(64.dp).clip(CircleShape).background(Color(0x14FFFFFF)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(painterResource(icon), contentDescription = null, tint = BbdColors.TextSecondary, modifier = Modifier.size(28.dp))
        }
        Spacer(Modifier.height(14.dp))
        Text(title, style = BbdTypography.titleMedium, color = BbdColors.TextPrimary, textAlign = TextAlign.Center)
        if (subtitle != null) {
            Spacer(Modifier.height(6.dp))
            Text(subtitle, style = BbdTypography.bodySmall, color = BbdColors.TextSecondary, textAlign = TextAlign.Center)
        }
    }
}

@Composable
fun SectionLabel(text: String, modifier: Modifier = Modifier) {
    Text(
        text = text,
        modifier = modifier,
        style = MaterialTheme.typography.labelMedium.copy(letterSpacing = 0.4.sp),
        color = BbdColors.TextTertiary,
    )
}

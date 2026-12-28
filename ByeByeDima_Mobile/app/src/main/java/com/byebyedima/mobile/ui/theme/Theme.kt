package com.byebyedima.mobile.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.byebyedima.mobile.R

object BbdColors {
    val Bg = Color(0xFF050508)
    val BgElevated = Color(0xFF0A0A12)
    val Surface = Color(0xFF101019)
    val SurfaceHigh = Color(0xFF161624)
    val Outline = Color(0xFF262638)
    val OutlineSoft = Color(0x1FFFFFFF)
    val TextPrimary = Color(0xFFF5F5FA)
    val TextSecondary = Color(0xFF9A9AB4)
    val TextTertiary = Color(0xFF6B6B85)
    val Success = Color(0xFF34D399)
    val Warning = Color(0xFFFBBF24)
    val Danger = Color(0xFFFB7185)
    val Ice = Color(0xFF38BDF8)

    // Accent gradients
    val GradSleep = listOf(Color(0xFF9F7AFF), Color(0xFF4F7BFF), Color(0xFF38BDF8))
    val GradFreeze = listOf(Color(0xFF67E8F9), Color(0xFF38BDF8), Color(0xFF3B82F6))
    val GradPlay = listOf(Color(0xFFFF8A7A), Color(0xFFFB7185), Color(0xFFF97316))
    val GradUpdate = listOf(Color(0xFFBEF264), Color(0xFF34D399), Color(0xFF10B981))
    val GradScreenTime = listOf(Color(0xFFFDBA74), Color(0xFFF472B6), Color(0xFFA78BFA))
    val GradChat = listOf(Color(0xFFF0ABFC), Color(0xFFC084FC), Color(0xFF818CF8))
    val GradDanger = listOf(Color(0xFFFF8A9B), Color(0xFFFB7185))
    val GradTitle = listOf(Color(0xFFE9D5FF), Color(0xFFA5B4FC), Color(0xFF7DD3FC), Color(0xFFA5F3FC))
}

@OptIn(ExperimentalTextApi::class)
val Manrope: FontFamily = FontFamily(
    Font(R.font.manrope_variable, FontWeight.Light, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(300))),
    Font(R.font.manrope_variable, FontWeight.Normal, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(400))),
    Font(R.font.manrope_variable, FontWeight.Medium, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(500))),
    Font(R.font.manrope_variable, FontWeight.SemiBold, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(600))),
    Font(R.font.manrope_variable, FontWeight.Bold, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(700))),
    Font(R.font.manrope_variable, FontWeight.ExtraBold, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(800))),
)

val BbdTypography = Typography(
    displayLarge = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 44.sp, lineHeight = 48.sp, letterSpacing = (-1.6).sp,
    ),
    displayMedium = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 38.sp, lineHeight = 42.sp, letterSpacing = (-1.2).sp,
    ),
    headlineLarge = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 30.sp, lineHeight = 34.sp, letterSpacing = (-0.8).sp,
    ),
    headlineMedium = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 26.sp, lineHeight = 31.sp, letterSpacing = (-0.6).sp,
    ),
    titleLarge = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 21.sp, lineHeight = 26.sp, letterSpacing = (-0.3).sp,
    ),
    titleMedium = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 17.sp, lineHeight = 22.sp, letterSpacing = (-0.1).sp,
    ),
    titleSmall = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 15.sp, lineHeight = 20.sp,
    ),
    bodyLarge = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Normal, fontSize = 16.sp, lineHeight = 23.sp,
    ),
    bodyMedium = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Normal, fontSize = 14.sp, lineHeight = 20.sp,
    ),
    bodySmall = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Normal, fontSize = 12.5.sp, lineHeight = 17.sp,
    ),
    labelLarge = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 15.sp, lineHeight = 20.sp, letterSpacing = 0.1.sp,
    ),
    labelMedium = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 16.sp, letterSpacing = 0.2.sp,
    ),
    labelSmall = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.sp, lineHeight = 14.sp, letterSpacing = 0.3.sp,
    ),
)

private val BbdColorScheme = darkColorScheme(
    primary = Color(0xFF9F8CFF),
    onPrimary = Color(0xFF0B0B14),
    secondary = Color(0xFF67E8F9),
    onSecondary = Color(0xFF06121A),
    background = BbdColors.Bg,
    onBackground = BbdColors.TextPrimary,
    surface = BbdColors.Surface,
    onSurface = BbdColors.TextPrimary,
    surfaceVariant = BbdColors.SurfaceHigh,
    onSurfaceVariant = BbdColors.TextSecondary,
    outline = BbdColors.Outline,
    error = BbdColors.Danger,
)

@Composable
fun ByeByeDimaTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = BbdColorScheme,
        typography = BbdTypography,
        content = content,
    )
}

fun gradientBrush(colors: List<Color>): Brush = Brush.linearGradient(colors)

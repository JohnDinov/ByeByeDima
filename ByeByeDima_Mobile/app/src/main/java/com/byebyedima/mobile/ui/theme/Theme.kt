package com.byebyedima.mobile.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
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

/**
 * "Night desk" palette: ink-navy paper, warm lamp amber, ivory type, cool sky for ice
 * and mint/coral for state. No neon rainbows, no purple gradients.
 */
object BbdColors {
    val Ink0 = Color(0xFF05080E)
    val Ink1 = Color(0xFF090E17)
    val Ink2 = Color(0xFF0F1622)
    val Ink3 = Color(0xFF162132)
    val Line = Color(0xFF223149)
    val LineSoft = Color(0xFF172235)

    val Ivory = Color(0xFFF4EFE3)
    val IvoryDim = Color(0xFFD9D3C6)
    val Muted = Color(0xFF94A1B5)
    val Dim = Color(0xFF5F6D83)

    val Amber = Color(0xFFF2B35C)
    val AmberHi = Color(0xFFFFD28A)
    val Gold = Color(0xFFE9C46A)
    val Mint = Color(0xFF7CD8B2)
    val Coral = Color(0xFFF07F74)
    val Sky = Color(0xFF7DB8D9)
    val Blood = Color(0xFFD94848)
    val BloodDeep = Color(0xFF8E1F22)

    // Compatibility aliases used across screens.
    val Bg = Ink0
    val BgElevated = Ink1
    val Surface = Ink2
    val SurfaceHigh = Ink3
    val Outline = Line
    val OutlineSoft = Color(0x1AF4EFE3)
    val TextPrimary = Ivory
    val TextSecondary = Muted
    val TextTertiary = Dim
    val Success = Mint
    val Warning = Amber
    val Danger = Coral
    val Ice = Sky

    // Feature accents: quiet two-stop gradients within one hue.
    val GradSleep = listOf(AmberHi, Amber)
    val GradFreeze = listOf(Sky, Color(0xFF5C9EC4))
    val GradPlay = listOf(Coral, Color(0xFFDD675C))
    val GradUpdate = listOf(Mint, Color(0xFF5EC49C))
    val GradScreenTime = listOf(Gold, Amber)
    val GradChat = listOf(AmberHi, Amber)
    val GradDanger = listOf(Coral, Color(0xFFD25F55))
    val GradScreamer = listOf(Color(0xFFE4645C), Blood)
    val GradTitle = listOf(Ivory, Ivory)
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

/** Editorial display serif with Cyrillic (Playfair Display, OFL). */
@OptIn(ExperimentalTextApi::class)
val BbdDisplay: FontFamily = FontFamily(
    Font(R.font.playfair_display, FontWeight.Normal, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(400))),
    Font(R.font.playfair_display, FontWeight.Medium, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(500))),
    Font(R.font.playfair_display, FontWeight.SemiBold, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(600))),
    Font(R.font.playfair_display, FontWeight.Bold, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(700))),
    Font(R.font.playfair_display, FontWeight.ExtraBold, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(800))),
)

/** Tabular technical mono (OFL) for clocks, countdowns and wheel digits. */
@OptIn(ExperimentalTextApi::class)
val BbdMono: FontFamily = FontFamily(
    Font(R.font.jetbrains_mono, FontWeight.Normal, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(400))),
    Font(R.font.jetbrains_mono, FontWeight.Medium, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(500))),
    Font(R.font.jetbrains_mono, FontWeight.SemiBold, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(600))),
    Font(R.font.jetbrains_mono, FontWeight.Bold, FontStyle.Normal, variationSettings = FontVariation.Settings(FontVariation.weight(700))),
)

val BbdTypography = Typography(
    displayLarge = TextStyle(
        fontFamily = BbdDisplay, fontWeight = FontWeight.Bold, fontSize = 60.sp, lineHeight = 62.sp, letterSpacing = (-0.6).sp,
    ),
    displayMedium = TextStyle(
        fontFamily = BbdDisplay, fontWeight = FontWeight.Bold, fontSize = 46.sp, lineHeight = 48.sp, letterSpacing = (-0.4).sp,
    ),
    headlineLarge = TextStyle(
        fontFamily = BbdDisplay, fontWeight = FontWeight.Bold, fontSize = 38.sp, lineHeight = 42.sp, letterSpacing = (-0.2).sp,
    ),
    headlineMedium = TextStyle(
        fontFamily = BbdDisplay, fontWeight = FontWeight.Bold, fontSize = 32.sp, lineHeight = 36.sp, letterSpacing = (-0.1).sp,
    ),
    titleLarge = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 21.sp, lineHeight = 26.sp, letterSpacing = (-0.4).sp,
    ),
    titleMedium = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 17.sp, lineHeight = 22.sp, letterSpacing = (-0.15).sp,
    ),
    titleSmall = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 15.sp, lineHeight = 20.sp, letterSpacing = (-0.05).sp,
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
        fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 12.5.sp, lineHeight = 16.sp, letterSpacing = 0.1.sp,
    ),
    labelSmall = TextStyle(
        fontFamily = Manrope, fontWeight = FontWeight.Medium, fontSize = 11.sp, lineHeight = 14.sp, letterSpacing = 0.2.sp,
    ),
)

private val BbdColorScheme = darkColorScheme(
    primary = BbdColors.Amber,
    onPrimary = BbdColors.Ink0,
    secondary = BbdColors.Sky,
    onSecondary = BbdColors.Ink0,
    background = BbdColors.Ink0,
    onBackground = BbdColors.Ivory,
    surface = BbdColors.Ink2,
    onSurface = BbdColors.Ivory,
    surfaceVariant = BbdColors.Ink3,
    onSurfaceVariant = BbdColors.Muted,
    outline = BbdColors.Line,
    error = BbdColors.Coral,
)

@Composable
fun ByeByeDimaTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = BbdColorScheme,
        typography = BbdTypography,
        content = content,
    )
}

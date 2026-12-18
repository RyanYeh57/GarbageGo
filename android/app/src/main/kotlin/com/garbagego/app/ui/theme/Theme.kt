package com.garbagego.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.unit.sp
import com.garbagego.app.R

/** Figma 變數，名稱和設計稿相同。 */
object GoColor {
    val Ink = Color(0xFF173B43)
    val Dark = Color(0xFF143740)
    val Paper = Color(0xFFF8F8F2)
    val White = Color(0xFFFFFFFF)
    val Muted = Color(0xFF4F686C)
    val Line = Color(0xFFD9E0D9)
    val Pale = Color(0xFFEEF1E9)
    val Teal = Color(0xFF17665A)
    val Mint = Color(0xFFD9EEE2)
    val Sun = Color(0xFFF6CD58)
    val Gold = Color(0xFFFFF0BC)
    val Amber = Color(0xFF80531D)
    val Air = Color(0xFFB8D9DA)
}

private fun notoSansTc(weight: FontWeight) = Font(
    R.font.noto_sans_tc,
    weight,
    variationSettings = FontVariation.Settings(FontVariation.weight(weight.weight)),
)

private val NotoSansTc = FontFamily(
    notoSansTc(FontWeight.Normal),
    notoSansTc(FontWeight.Medium),
    notoSansTc(FontWeight.Bold),
)

private val SpaceGrotesk = FontFamily(
    Font(
        R.font.space_grotesk,
        FontWeight.Bold,
        variationSettings = FontVariation.Settings(FontVariation.weight(FontWeight.Bold.weight)),
    ),
)

private val BarlowCondensed = FontFamily(Font(R.font.barlow_condensed_semibold, FontWeight.SemiBold))

private fun style(family: FontFamily, weight: FontWeight, size: Int, lineHeight: Int) = TextStyle(
    color = GoColor.Ink,
    fontFamily = family,
    fontWeight = weight,
    fontSize = size.sp,
    lineHeight = lineHeight.sp,
    lineHeightStyle = LineHeightStyle(LineHeightStyle.Alignment.Center, LineHeightStyle.Trim.None),
)

/** Figma 文字樣式，名稱和設計稿相同。 */
object GoType {
    val Hero = style(NotoSansTc, FontWeight.Bold, 31, 42)
    val Title = style(NotoSansTc, FontWeight.Bold, 25, 36)
    val Sub = style(NotoSansTc, FontWeight.Bold, 19, 28)
    val Bold = style(NotoSansTc, FontWeight.Bold, 15, 24)
    val Body = style(NotoSansTc, FontWeight.Normal, 15, 24)
    val Medium = style(NotoSansTc, FontWeight.Medium, 14, 22)
    val Small = style(NotoSansTc, FontWeight.Normal, 13, 20)
    val Tag = style(NotoSansTc, FontWeight.Bold, 12, 18)
    val Num = style(BarlowCondensed, FontWeight.SemiBold, 58, 60)
    val Time = style(BarlowCondensed, FontWeight.SemiBold, 32, 36)
    val Word = style(SpaceGrotesk, FontWeight.Bold, 24, 28)
    val En = style(SpaceGrotesk, FontWeight.Bold, 11, 16)
}

/** 設計稿只有淺色版，所以不做深色主題。 */
@Composable
fun GarbageGoTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = lightColorScheme(
            primary = GoColor.Teal,
            onPrimary = GoColor.White,
            background = GoColor.Paper,
            onBackground = GoColor.Ink,
            surface = GoColor.Paper,
            onSurface = GoColor.Ink,
            onSurfaceVariant = GoColor.Muted,
            surfaceContainerHigh = GoColor.White,
            outline = GoColor.Line,
        ),
        content = content,
    )
}

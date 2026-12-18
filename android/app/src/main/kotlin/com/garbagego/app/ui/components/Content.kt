package com.garbagego.app.ui.components

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.wrapContentHeight
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.garbagego.app.R
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType

/** 頁首下方可捲動的內容，左右 24。 */
@Composable
fun ScrollContent(
    top: Dp,
    gap: Dp,
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .navigationBarsPadding()
            .padding(PaddingValues(24.dp, top, 24.dp, 24.dp)),
        Arrangement.spacedBy(gap),
        content = content,
    )
}

@Composable
fun SmallText(text: String, modifier: Modifier = Modifier, color: Color = GoColor.Muted) =
    Text(text, modifier, style = GoType.Small, color = color)

/**
 * 單行的大數字（[GoType.Num]、[GoType.Time]）。字型原生高度比設計稿的行高大，Text 會照原生高度排，
 * 中文借用系統字型時又更高，所以這裡把高度固定成行高。
 */
@Composable
fun NumberText(text: String, style: TextStyle, color: Color = GoColor.Ink) {
    val height = with(LocalDensity.current) { style.lineHeight.toDp() }
    Text(
        text,
        Modifier.height(height).wrapContentHeight(unbounded = true),
        style = style,
        color = color,
        softWrap = false,
        maxLines = 1,
    )
}

@Composable
fun Heading(text: String, modifier: Modifier = Modifier, style: TextStyle = GoType.Hero) =
    Text(text, modifier.semantics { heading() }, style = style)

/** 小字說明＋大標題。 */
@Composable
fun TitleBlock(caption: String, title: String, gap: Dp = 0.dp) {
    Column(verticalArrangement = Arrangement.spacedBy(gap)) {
        SmallText(caption)
        Heading(title)
    }
}

@Composable
fun SectionTitle(text: String, trailing: @Composable () -> Unit = {}) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 44.dp),
        Arrangement.SpaceBetween,
        Alignment.CenterVertically,
    ) {
        Heading(text, style = GoType.Sub)
        trailing()
    }
}

@Composable
fun Line(modifier: Modifier = Modifier, color: Color = GoColor.Line) = HorizontalDivider(modifier, 1.dp, color)

enum class Tone(val background: Color, val foreground: Color) {
    Mint(GoColor.Mint, GoColor.Teal),
    Gold(GoColor.Gold, GoColor.Amber),
    Pale(GoColor.Pale, GoColor.Ink),
}

@Composable
fun Badge(text: String, tone: Tone, modifier: Modifier = Modifier, @DrawableRes icon: Int? = null) {
    Row(
        modifier.clip(RoundedCornerShape(7.dp)).background(tone.background).padding(horizontal = 9.dp, vertical = 4.dp),
        Arrangement.spacedBy(5.dp),
        Alignment.CenterVertically,
    ) {
        if (icon != null) GoIcon(icon, 14.dp, tone.foreground)
        Text(text, style = GoType.Tag, color = tone.foreground)
    }
}

/** 提醒框。[Tone.Pale] 用在一般說明，文字改成 muted。 */
@Composable
fun Notice(text: String, tone: Tone = Tone.Gold) {
    val color = if (tone == Tone.Pale) GoColor.Muted else tone.foreground
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(tone.background)
            .padding(horizontal = 13.dp, vertical = 12.dp),
        Arrangement.spacedBy(9.dp),
        Alignment.CenterVertically,
    ) {
        GoIcon(R.drawable.ic_info, 19.dp, color)
        SmallText(text, color = color)
    }
}

/** 圖示加一行字。 */
@Composable
fun IconText(
    @DrawableRes icon: Int,
    text: String,
    iconSize: Dp = 17.dp,
    iconTint: Color = GoColor.Ink,
    style: TextStyle = GoType.Medium,
    color: Color = GoColor.Ink,
) {
    Row(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) {
        GoIcon(icon, iconSize, iconTint)
        Text(text, style = style, color = color)
    }
}

@Composable
fun KeyValueRow(key: String, value: String) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 40.dp).padding(vertical = 6.dp),
        Arrangement.SpaceBetween,
        Alignment.CenterVertically,
    ) {
        Text(key, style = GoType.Medium, color = GoColor.Muted)
        Spacer(Modifier.width(16.dp))
        Text(value, Modifier.weight(1f, fill = false), style = GoType.Bold, textAlign = TextAlign.End)
    }
}

@Composable
fun IconTile(@DrawableRes icon: Int, size: Dp, radius: Dp, iconSize: Dp, background: Color, tint: Color) {
    Box(
        Modifier.size(size).clip(RoundedCornerShape(radius)).background(background),
        contentAlignment = Alignment.Center,
    ) { GoIcon(icon, iconSize, tint) }
}

/** 站點清單的一列：站號、地址、一行說明。沒有站號時改放卡車圖示。 */
@Composable
fun StopRow(number: String?, title: String, meta: String, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clickable(role = Role.Button, onClick = onClick)
            .heightIn(min = 68.dp)
            .padding(2.dp),
        Arrangement.spacedBy(12.dp),
        Alignment.CenterVertically,
    ) {
        if (number == null) {
            IconTile(R.drawable.ic_truck, 40.dp, 13.dp, 18.dp, GoColor.Pale, GoColor.Ink)
        } else {
            Box(
                Modifier.size(40.dp).clip(RoundedCornerShape(13.dp)).background(GoColor.Pale),
                contentAlignment = Alignment.Center,
            ) { Text(number, style = GoType.En) }
        }
        Column(Modifier.weight(1f)) {
            Text(title, style = GoType.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            SmallText(meta)
        }
        GoIcon(R.drawable.ic_chevron_right, 21.dp, GoColor.Muted)
    }
}

@Composable
fun LoadingContent(modifier: Modifier = Modifier, text: String = "查詢中…") {
    Column(
        modifier.fillMaxSize(),
        Arrangement.spacedBy(14.dp, Alignment.CenterVertically),
        Alignment.CenterHorizontally,
    ) {
        CircularProgressIndicator(Modifier.size(32.dp), GoColor.Teal, 3.dp)
        SmallText(text)
    }
}

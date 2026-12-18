package com.garbagego.app.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.garbagego.app.R
import com.garbagego.app.core.Tab
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType

/** 左邊返回、中間標題、右邊最多一個按鈕。 */
@Composable
fun ScreenHeader(title: String, onBack: () -> Unit, trailing: @Composable () -> Unit = {}) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 60.dp).padding(horizontal = 18.dp),
        Arrangement.SpaceBetween,
        Alignment.CenterVertically,
    ) {
        CircleButton(R.drawable.ic_arrow_back, "返回", onBack)
        Text(
            title,
            Modifier.weight(1f).semantics { heading() },
            style = GoType.Bold,
            textAlign = TextAlign.Center,
        )
        Box(Modifier.size(44.dp)) { trailing() }
    }
}

@Composable
fun BrandHeader(trailing: @Composable () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 60.dp).padding(horizontal = 22.dp),
        Arrangement.SpaceBetween,
        Alignment.CenterVertically,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconTile(R.drawable.ic_truck, 36.dp, 11.dp, 22.dp, GoColor.Sun, GoColor.Ink)
            Spacer(Modifier.width(9.dp))
            Text("GarbageGo", style = GoType.Word)
        }
        trailing()
    }
}

/** 頁首右側的出發地區，點了可以換。 */
@Composable
fun AreaButton(area: String?, onClick: () -> Unit) {
    Row(
        Modifier
            .clip(RoundedCornerShape(22.dp))
            .clickable(onClickLabel = "更換出發位置", role = Role.Button, onClick = onClick)
            .heightIn(min = 44.dp)
            .padding(start = 4.dp),
        Arrangement.spacedBy(4.dp),
        Alignment.CenterVertically,
    ) {
        GoIcon(R.drawable.ic_place, 17.dp, GoColor.Ink)
        Text(area ?: "出發位置", style = GoType.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
        GoIcon(R.drawable.ic_expand_more, 17.dp, GoColor.Ink)
    }
}

@Composable
fun BottomBar(selected: Tab, onSelect: (Tab) -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .background(GoColor.White)
            .navigationBarsPadding()
            .heightIn(min = 54.dp)
            .padding(horizontal = 17.dp)
            .selectableGroup(),
        Arrangement.SpaceBetween,
        Alignment.CenterVertically,
    ) {
        BottomTab("推薦", R.drawable.ic_dashboard, selected == Tab.Recommend) { onSelect(Tab.Recommend) }
        BottomTab("地圖", R.drawable.ic_map, selected == Tab.Map) { onSelect(Tab.Map) }
        BottomTab("問清運", R.drawable.ic_chat, selected == Tab.Chat) { onSelect(Tab.Chat) }
    }
}

@Composable
private fun BottomTab(text: String, icon: Int, selected: Boolean, onClick: () -> Unit) {
    val color = if (selected) GoColor.White else GoColor.Muted
    Row(
        Modifier
            .clip(RoundedCornerShape(22.dp))
            .background(if (selected) GoColor.Ink else GoColor.White)
            .selectable(selected, role = Role.Tab, onClick = onClick)
            .width(108.dp)
            .height(44.dp),
        Arrangement.spacedBy(7.dp, Alignment.CenterHorizontally),
        Alignment.CenterVertically,
    ) {
        GoIcon(icon, 20.dp, color)
        Text(text, style = GoType.Medium, color = color, maxLines = 1)
    }
}

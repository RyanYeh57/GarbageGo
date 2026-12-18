package com.garbagego.app.feature.datainfo

import androidx.annotation.DrawableRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.dp
import com.garbagego.app.R
import com.garbagego.app.ui.components.IconTile
import com.garbagego.app.ui.components.Line
import com.garbagego.app.ui.components.Screen
import com.garbagego.app.ui.components.ScreenHeader
import com.garbagego.app.ui.components.ScrollContent
import com.garbagego.app.ui.components.SecondaryButton
import com.garbagego.app.ui.components.SmallText
import com.garbagego.app.ui.components.TitleBlock
import com.garbagego.app.ui.components.Tone
import com.garbagego.app.ui.theme.GoType

/** 靜態說明頁，沒有狀態，所以沒有 ViewModel。 */
@Composable
fun DataInfoScreen(onBack: () -> Unit) = Screen {
    ScreenHeader("資料說明", onBack)
    ScrollContent(top = 15.dp, gap = 16.dp) {
        TitleBlock("收運資訊", "時間怎麼看？")
        Text("先看時間的來源，再決定要不要出發。每一站都會標出使用的依據。", style = GoType.Body)
        Line()
        Item(R.drawable.ic_my_location, Tone.Mint, "車輛 GPS 估計", "以車輛最近回報的位置估計，畫面顯示的是可能抵達區間。")
        Item(R.drawable.ic_schedule, Tone.Mint, "歷史推估", "依過往相同星期的到點紀錄估計，當下車況仍可能不同。")
        Item(R.drawable.ic_calendar, Tone.Gold, "僅有表定", "只有清運班表，實際到點時間待確認。")
        Item(R.drawable.ic_warning, Tone.Gold, "GPS 已過期", "車輛回報超過 15 分鐘，依剩餘資料改用歷史紀錄或班表。")
        Line()
        Item(R.drawable.ic_walk, Tone.Mint, "步行路線與粗估", "取得路網時顯示步行路線。僅有直線估算時會標明粗估。")
        SecondaryButton("回到收運資訊", R.drawable.ic_arrow_back, onBack)
    }
}

@Composable
private fun Item(@DrawableRes icon: Int, tone: Tone, title: String, text: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(11.dp)) {
        IconTile(icon, 39.dp, 12.dp, 21.dp, tone.background, tone.foreground)
        Column {
            Text(title, style = GoType.Bold)
            SmallText(text)
        }
    }
}

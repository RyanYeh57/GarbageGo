package com.garbagego.app.ui.components

import androidx.annotation.DrawableRes
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.dp
import com.garbagego.app.R
import com.garbagego.app.data.ApiError
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType

fun ApiError.title(): String = when (this) {
    ApiError.Unreachable, ApiError.Timeout -> "暫時查不到收運資訊"
    ApiError.NotFound -> "找不到這個收運點"
    ApiError.RateLimited -> "太多人在問了"
    is ApiError.Server -> "伺服器出錯"
    ApiError.BadResponse -> "連到的服務不對"
}

fun ApiError.body(): String = when (this) {
    ApiError.Unreachable -> "目前無法連到服務。確認網路後再試一次，即可重新查詢附近的站點。"
    ApiError.Timeout -> "服務太久沒有回應。請稍等一下，再重新查詢。"
    ApiError.NotFound -> "這一站可能已經調整，請從附近站點重新選擇。"
    ApiError.RateLimited -> "請等一下再試。"
    is ApiError.Server -> "服務暫時有問題（錯誤 $status）。請稍後再試一次。"
    ApiError.BadResponse -> "收到的內容不是 GarbageGo 的格式。請檢查連線設定裡的後端網址。"
}

/** 整頁的錯誤或空狀態（設計稿 20）。 */
@Composable
fun ProblemContent(
    @DrawableRes icon: Int,
    title: String,
    body: String,
    actions: @Composable ColumnScope.() -> Unit,
) {
    ScrollContent(top = 36.dp, gap = 17.dp) {
        IconTile(icon, 58.dp, 18.dp, 30.dp, GoColor.Gold, GoColor.Amber)
        Heading(title, style = GoType.Title)
        Text(body, style = GoType.Body)
        actions()
    }
}

@Composable
fun ErrorContent(error: ApiError, onRetry: () -> Unit, more: @Composable ColumnScope.() -> Unit = {}) {
    val icon = if (error == ApiError.Unreachable || error == ApiError.Timeout) R.drawable.ic_wifi else R.drawable.ic_warning
    ProblemContent(icon, error.title(), error.body()) {
        if (error != ApiError.NotFound) PrimaryButton("重新查詢", R.drawable.ic_refresh, onRetry)
        more()
    }
}

@Composable
fun NeedsOriginContent(onChoose: () -> Unit) {
    ProblemContent(
        R.drawable.ic_place,
        "先選出發位置",
        "用出發位置估算步行時間，才能找出比較有機會趕上的收運點。",
    ) { PrimaryButton("選擇出發位置", R.drawable.ic_my_location, onChoose) }
}

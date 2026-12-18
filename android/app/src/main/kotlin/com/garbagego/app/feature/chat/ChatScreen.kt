package com.garbagego.app.feature.chat

import androidx.activity.compose.BackHandler
import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.input.InputTransformation
import androidx.compose.foundation.text.input.maxLengthTrim
import androidx.compose.foundation.text.input.rememberTextFieldState
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.garbagego.app.R
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Tab
import com.garbagego.app.data.ApiError
import com.garbagego.app.ui.components.BottomBar
import com.garbagego.app.ui.components.BrandHeader
import com.garbagego.app.ui.components.CircleButton
import com.garbagego.app.ui.components.CollectEffects
import com.garbagego.app.ui.components.GoIcon
import com.garbagego.app.ui.components.Heading
import com.garbagego.app.ui.components.IconText
import com.garbagego.app.ui.components.IconTile
import com.garbagego.app.ui.components.Notice
import com.garbagego.app.ui.components.PrimaryButton
import com.garbagego.app.ui.components.Screen
import com.garbagego.app.ui.components.ScreenHeader
import com.garbagego.app.ui.components.ScrollContent
import com.garbagego.app.ui.components.SecondaryButton
import com.garbagego.app.ui.components.SectionTitle
import com.garbagego.app.ui.components.SmallText
import com.garbagego.app.ui.components.Tone
import com.garbagego.app.ui.components.body
import com.garbagego.app.ui.components.title
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType

@Composable
fun ChatRoute(viewModel: ChatViewModel, navigate: (Nav) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    CollectEffects(viewModel.effects, navigate)
    BackHandler(enabled = state.stage != ChatStage.Entry) { viewModel.onIntent(ChatIntent.Back) }
    ChatScreen(state, viewModel::onIntent)
}

@Composable
fun ChatScreen(state: ChatState, onIntent: (ChatIntent) -> Unit) = Screen {
    when (state.stage) {
        ChatStage.Entry -> EntryStage(state, onIntent)
        ChatStage.Draft -> DraftStage(state, onIntent)
        ChatStage.Answer -> AnswerStage(state, onIntent)
    }
}

@Composable
private fun InfoButton(onIntent: (ChatIntent) -> Unit) =
    CircleButton(R.drawable.ic_info, "資料說明", { onIntent(ChatIntent.OpenDataInfo) })

@Composable
private fun ColumnScope.EntryStage(state: ChatState, onIntent: (ChatIntent) -> Unit) {
    BrandHeader { InfoButton(onIntent) }
    Box(Modifier.weight(1f)) {
        ScrollContent(top = 23.dp, gap = 13.dp) {
            IconTile(R.drawable.ic_chat, 60.dp, 19.dp, 31.dp, GoColor.Ink, GoColor.Sun)
            Heading("想問什麼清運問題？")
            Text("用自己的話問附近站點、班表，或現在出發還來不來得及。", style = GoType.Body, color = GoColor.Muted)
            state.place?.let { IconText(R.drawable.ic_place, it, iconTint = GoColor.Teal, color = GoColor.Teal) }
            Spacer(Modifier.size(6.dp))
            SectionTitle("可以這樣問")
            Suggestion(R.drawable.ic_walk, "現在出門，去哪一站比較來得及？", onIntent)
            Suggestion(R.drawable.ic_calendar, "附近今天哪些站收資源回收？", onIntent)
        }
    }
    AskBar("輸入清運問題…", onIntent)
    BottomBar(Tab.Chat) { onIntent(ChatIntent.SelectTab(it)) }
}

@Composable
private fun Suggestion(@DrawableRes icon: Int, text: String, onIntent: (ChatIntent) -> Unit) {
    Surface(
        onClick = { onIntent(ChatIntent.Send(text)) },
        shape = RoundedCornerShape(13.dp),
        color = GoColor.White,
        border = BorderStroke(1.dp, GoColor.Line),
    ) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 52.dp).padding(horizontal = 13.dp, vertical = 8.dp),
            Arrangement.spacedBy(9.dp),
            Alignment.CenterVertically,
        ) {
            GoIcon(icon, 19.dp, GoColor.Teal)
            Text(text, Modifier.weight(1f), style = GoType.Medium)
            GoIcon(R.drawable.ic_arrow_forward, 17.dp, GoColor.Teal)
        }
    }
}

/** 底部的輸入列；點了進到「撰寫問題」。 */
@Composable
private fun AskBar(placeholder: String, onIntent: (ChatIntent) -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, bottom = 12.dp),
        Arrangement.spacedBy(26.dp),
    ) {
        Surface(
            onClick = { onIntent(ChatIntent.OpenDraft) },
            modifier = Modifier.weight(1f),
            shape = RoundedCornerShape(13.dp),
            color = GoColor.White,
            border = BorderStroke(1.dp, GoColor.Line),
        ) {
            Box(Modifier.heightIn(min = 52.dp).padding(horizontal = 13.dp), Alignment.CenterStart) {
                SmallText(placeholder)
            }
        }
        Surface(
            onClick = { onIntent(ChatIntent.OpenDraft) },
            modifier = Modifier.size(52.dp),
            shape = RoundedCornerShape(15.dp),
            color = GoColor.Dark,
        ) {
            Box(contentAlignment = Alignment.Center) {
                GoIcon(R.drawable.ic_send, 22.dp, GoColor.White, description = "撰寫問題")
            }
        }
    }
}

@Composable
private fun DraftStage(state: ChatState, onIntent: (ChatIntent) -> Unit) {
    ScreenHeader("清運問答", { onIntent(ChatIntent.Back) })
    val focus = remember { FocusRequester() }
    // 輸入中的文字留在畫面端，只把結果送進 ViewModel：繞一圈再寫回來會打斷注音組字。
    val field = rememberTextFieldState(state.draft)
    LaunchedEffect(field) { snapshotFlow { field.text.toString() }.collect { onIntent(ChatIntent.DraftChanged(it)) } }
    LaunchedEffect(Unit) { focus.requestFocus() }
    ScrollContent(top = 24.dp, gap = 17.dp, modifier = Modifier.imePadding()) {
        Heading("撰寫問題")
        state.place?.let {
            IconText(R.drawable.ic_place, "以${it.replace(" · ", "")}查詢", iconTint = GoColor.Teal, color = GoColor.Teal)
        }
        Column(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(13.dp))
                .background(GoColor.White)
                .border(1.dp, GoColor.Teal, RoundedCornerShape(13.dp))
                .padding(horizontal = 17.dp, vertical = 16.dp),
            Arrangement.spacedBy(12.dp),
        ) {
            Text("你的問題", style = GoType.Tag, color = GoColor.Teal)
            BasicTextField(
                field,
                Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = "你的問題" },
                inputTransformation = InputTransformation.maxLengthTrim(MAX_QUESTION_LENGTH),
                textStyle = GoType.Body,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                onKeyboardAction = { onIntent(ChatIntent.SendDraft) },
                cursorBrush = SolidColor(GoColor.Teal),
            )
            SmallText("${state.draft.length} / $MAX_QUESTION_LENGTH", Modifier.align(Alignment.End))
        }
        PrimaryButton("送出問題", R.drawable.ic_send, { onIntent(ChatIntent.SendDraft) })
        SmallText("每次提問都是獨立的，AI 不記得上一題。問題會送到後端的 AI 服務，請不要輸入個人資料。")
    }
}

@Composable
private fun ColumnScope.AnswerStage(state: ChatState, onIntent: (ChatIntent) -> Unit) {
    ScreenHeader("清運問答", { onIntent(ChatIntent.Back) }) { InfoButton(onIntent) }
    Box(Modifier.weight(1f)) {
        ScrollContent(top = 17.dp, gap = 17.dp) {
            Text(
                state.question,
                Modifier
                    .widthIn(max = 286.dp)
                    .clip(RoundedCornerShape(15.dp))
                    .background(GoColor.Ink)
                    .padding(horizontal = 14.dp, vertical = 12.dp),
                style = GoType.Medium,
                color = GoColor.White,
            )
            IconText(R.drawable.ic_truck, "GarbageGo", 18.dp, GoColor.Teal, GoType.En, GoColor.Teal)
            Column(
                Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                Arrangement.spacedBy(17.dp),
            ) {
                when (val answer = state.answer) {
                    null, Answer.Thinking -> Row(
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        CircularProgressIndicator(Modifier.size(20.dp), GoColor.Teal, 2.dp)
                        Text("思考中…", style = GoType.Body, color = GoColor.Muted)
                    }

                    is Answer.Failed -> FailedAnswer(answer.error, onIntent)
                    is Answer.Ready -> ReadyAnswer(answer, onIntent)
                }
            }
        }
    }
    if (state.answer != null && state.answer != Answer.Thinking) AskBar("再問一個清運問題…", onIntent)
    BottomBar(Tab.Chat) { onIntent(ChatIntent.SelectTab(it)) }
}

@Composable
private fun ReadyAnswer(answer: Answer.Ready, onIntent: (ChatIntent) -> Unit) {
    answer.title?.let { Heading(it, style = GoType.Title) }
    Text(answer.reply, style = GoType.Body)
    if (answer.basis == null) {
        Notice("這則回答沒有查詢站點資料，請以班表和推薦結果為準。", Tone.Gold)
    } else {
        Column(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(13.dp))
                .background(GoColor.Pale)
                .padding(horizontal = 15.dp, vertical = 13.dp),
            Arrangement.spacedBy(6.dp),
        ) {
            Text("回答依據", style = GoType.Tag, color = GoColor.Teal)
            Text(answer.basis, style = GoType.Medium)
            SmallText("${answer.time} 查詢")
        }
    }
    answer.stopId?.let {
        SecondaryButton("查看站點與時間", R.drawable.ic_chevron_right, { onIntent(ChatIntent.OpenStop(it)) })
    }
}

/** 不論 503 或其他錯誤，都退回按鈕推薦（app-integration.md §6）。 */
@Composable
private fun FailedAnswer(error: ApiError, onIntent: (ChatIntent) -> Unit) {
    if (error == ApiError.RateLimited) {
        Heading(error.title(), style = GoType.Title)
        Text(error.body(), style = GoType.Body)
    } else {
        Heading("AI 助理暫時不能用", style = GoType.Title)
        Text("可以直接看推薦站點，一樣會比對步行時間和車輛位置。", style = GoType.Body)
    }
    PrimaryButton("改看推薦站點", R.drawable.ic_dashboard, { onIntent(ChatIntent.SelectTab(Tab.Recommend)) })
}

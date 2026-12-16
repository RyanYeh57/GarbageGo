package com.garbagego.app.feature.chat

import androidx.lifecycle.viewModelScope
import com.garbagego.app.core.MviViewModel
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.core.Tab
import com.garbagego.app.data.ApiError
import com.garbagego.app.data.ApiResult
import com.garbagego.app.data.GarbageGoRepository
import com.garbagego.app.data.SessionStore
import com.garbagego.app.data.api.ChatResponse
import com.garbagego.app.data.api.ChatToolName
import com.garbagego.app.domain.SERVICE_RADIUS_M
import com.garbagego.app.domain.dateTimeText
import com.garbagego.app.domain.placeText
import com.garbagego.app.domain.shortAddress
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

const val MAX_QUESTION_LENGTH = 500

enum class ChatStage { Entry, Draft, Answer }

data class ChatState(
    val stage: ChatStage = ChatStage.Entry,
    /** 「臺中市西區 · 示範里」；還不知道時是 null。 */
    val place: String? = null,
    val draft: String = "",
    val question: String = "",
    val answer: Answer? = null,
)

sealed interface Answer {
    data object Thinking : Answer
    data class Failed(val error: ApiError) : Answer
    data class Ready(
        val title: String?,
        val reply: String,
        /** AI 實際查了哪些資料；什麼都沒查時是 null，畫面要提醒。 */
        val basis: String?,
        val time: String,
        val stopId: Long?,
    ) : Answer
}

sealed interface ChatIntent {
    data object OpenDraft : ChatIntent
    data class DraftChanged(val text: String) : ChatIntent
    data object SendDraft : ChatIntent
    data class Send(val question: String) : ChatIntent
    data class OpenStop(val stopId: Long) : ChatIntent
    data object OpenDataInfo : ChatIntent
    data object Back : ChatIntent
    data class SelectTab(val tab: Tab) : ChatIntent
}

/** 每次提問都是獨立的：`/chat` 不記得上一題，App 也不保存對話。 */
class ChatViewModel(
    private val repository: GarbageGoRepository,
    private val session: SessionStore,
) : MviViewModel<ChatState, ChatIntent, Nav>(ChatState()) {

    private var request: Job? = null

    init {
        session.origin.value?.let { origin ->
            viewModelScope.launch {
                val stops = (repository.nearby(origin, SERVICE_RADIUS_M) as? ApiResult.Ok)?.value
                reduce { copy(place = stops?.firstOrNull()?.placeText) }
            }
        }
    }

    override fun onIntent(intent: ChatIntent) {
        when (intent) {
            ChatIntent.OpenDraft -> reduce { copy(stage = ChatStage.Draft) }
            is ChatIntent.DraftChanged -> reduce { copy(draft = intent.text.take(MAX_QUESTION_LENGTH)) }
            ChatIntent.SendDraft -> send(state.value.draft)
            is ChatIntent.Send -> send(intent.question)
            is ChatIntent.OpenStop -> emit(Nav.To(Route.StopDetail(intent.stopId)))
            ChatIntent.OpenDataInfo -> emit(Nav.To(Route.DataInfo))
            ChatIntent.Back -> back()
            is ChatIntent.SelectTab -> emit(Nav.SwitchTab(intent.tab))
        }
    }

    private fun back() {
        when (state.value.stage) {
            ChatStage.Draft -> reduce { copy(stage = if (answer == null) ChatStage.Entry else ChatStage.Answer) }
            ChatStage.Answer -> {
                request?.cancel()
                reduce { copy(stage = ChatStage.Entry, question = "", answer = null) }
            }

            ChatStage.Entry -> emit(Nav.Back)
        }
    }

    private fun send(text: String) {
        val question = text.trim()
        if (question.isEmpty() || request?.isActive == true) return
        val origin = session.origin.value
        if (origin == null) {
            emit(Nav.To(Route.Origin))
            return
        }
        reduce { copy(stage = ChatStage.Answer, draft = "", question = question, answer = Answer.Thinking) }
        request = viewModelScope.launch {
            val answer = when (val result = repository.chat(question, origin)) {
                is ApiResult.Failed -> Answer.Failed(result.error)
                is ApiResult.Ok -> result.value.toAnswer()
            }
            reduce { copy(answer = answer) }
        }
    }
}

private fun ChatResponse.toAnswer(): Answer.Ready {
    val primary = recommendation()?.primary
    val basis = toolResults.filter { it.error == null }.flatMap {
        when (it.tool) {
            ChatToolName.RecommendStops -> listOf("附近收運點", "步行估計", "預估到點時間")
            ChatToolName.NearbyStops -> listOf("附近收運點", "今日表定班表")
            ChatToolName.Unknown -> emptyList()
        }
    }
    return Answer.Ready(
        title = primary?.let { "先去${it.stop.shortAddress}" },
        reply = reply,
        basis = basis.distinct().joinToString("、").ifEmpty { null },
        time = dateTimeText(at),
        stopId = primary?.stop?.id,
    )
}

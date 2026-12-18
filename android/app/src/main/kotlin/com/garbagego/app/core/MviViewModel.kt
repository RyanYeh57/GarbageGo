package com.garbagego.app.core

import androidx.lifecycle.ViewModel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.flow.update

/**
 * 單向資料流：畫面只送 Intent 進 [onIntent]，只讀 [state]；只做一次的事（導頁、要求權限）走 [effects]。
 */
abstract class MviViewModel<State, Intent, Effect>(initial: State) : ViewModel() {
    private val _state = MutableStateFlow(initial)
    val state: StateFlow<State> = _state.asStateFlow()

    private val _effects = Channel<Effect>(Channel.BUFFERED)
    val effects: Flow<Effect> = _effects.receiveAsFlow()

    abstract fun onIntent(intent: Intent)

    protected fun reduce(block: State.() -> State) = _state.update(block)

    protected fun emit(effect: Effect) {
        _effects.trySend(effect)
    }
}

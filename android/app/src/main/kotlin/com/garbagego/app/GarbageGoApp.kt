package com.garbagego.app

import android.app.Application

class GarbageGoApp : Application() {
    val container by lazy { AppContainer(this) }
}

package com.byebyedima.mobile

import android.app.Application
import com.byebyedima.mobile.data.AppGraph

class ByeByeDimaApp : Application() {
    lateinit var graph: AppGraph
        private set

    override fun onCreate() {
        super.onCreate()
        graph = AppGraph(this)
    }
}

package com.byebyedima.mobile.ui.screens

import android.graphics.BitmapFactory
import android.util.Base64
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.AppInfo
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.IconCircleButton
import com.byebyedima.mobile.ui.components.NightBackground
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.NightTag
import com.byebyedima.mobile.ui.components.Reveal
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.components.bounceClick
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlinx.coroutines.delay

@Composable
fun FreezeScreen(
    connState: ConnectionUiState,
    onBack: () -> Unit,
    onOpenConnect: () -> Unit,
    onMessage: (String) -> Unit,
    vm: FreezeViewModel = viewModel(),
) {
    val apps by vm.apps.collectAsStateWithLifecycle()
    val loading by vm.loading.collectAsStateWithLifecycle()
    val refreshing by vm.refreshing.collectAsStateWithLifecycle()
    val pending by vm.pending.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    val lifecycleOwner = LocalLifecycleOwner.current
    val connected = connState.status == ConnectionStatus.CONNECTED
    val messages = vm.messages

    LaunchedEffect(connected) {
        if (connected) vm.refresh(showSpinner = apps.isEmpty()) else if (apps.isEmpty()) vm.refresh()
    }
    LaunchedEffect(Unit) {
        lifecycleOwner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            while (true) {
                delay(4000)
                if (connected) vm.refresh()
            }
        }
    }

    val frozenCount = apps.count { it.frozen }

    NightBackground(modifier = Modifier.fillMaxSize(), accent = BbdColors.Sky, showMoon = false) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(4.dp))
            ScreenHeader(
                title = "Заморозить",
                onBack = onBack,
                trailing = { RefreshButton(refreshing = refreshing, onClick = { vm.refresh(showSpinner = apps.isEmpty()) }) },
            )
            Spacer(Modifier.height(8.dp))

            when {
                apps.isEmpty() && (loading || connState.status == ConnectionStatus.CONNECTING || (connState.status == ConnectionStatus.NOT_CONFIGURED && error == null)) -> {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = BbdColors.Sky, strokeWidth = 2.5.dp, modifier = Modifier.size(28.dp))
                    }
                }
                apps.isEmpty() && error != null -> {
                    Column(
                        modifier = Modifier.fillMaxSize().padding(horizontal = 20.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        EmptyState(icon = R.drawable.ic_desktop, title = "ПК недоступен", subtitle = error, accent = BbdColors.Sky)
                        Spacer(Modifier.height(12.dp))
                        if (connState.status == ConnectionStatus.NOT_CONFIGURED || connState.authLost) {
                            GradientButton(
                                text = "Подключить компьютер",
                                onClick = onOpenConnect,
                                gradient = BbdColors.GradFreeze,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_wifi,
                            )
                        } else {
                            GhostButton(text = "Повторить", onClick = { vm.refresh(showSpinner = true) }, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh)
                        }
                    }
                }
                apps.isEmpty() -> {
                    Column(
                        modifier = Modifier.fillMaxSize().padding(horizontal = 20.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        EmptyState(icon = R.drawable.ic_snowflake, title = "Пусто", subtitle = "Запустите приложения на ПК.", accent = BbdColors.Sky)
                    }
                }
                else -> {
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(start = 18.dp, end = 18.dp, top = 4.dp, bottom = 18.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        item(key = "summary") {
                            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 2.dp)) {
                                if (connState.status != ConnectionStatus.CONNECTED) {
                                    Text("Нет связи · последние данные", style = BbdTypography.labelMedium, color = BbdColors.Amber)
                                } else {
                                    Text("Приложений: ${apps.size}", style = BbdTypography.labelMedium, color = BbdColors.Muted)
                                    if (frozenCount > 0) {
                                        Spacer(Modifier.width(8.dp))
                                        NightTag("заморожено $frozenCount", BbdColors.Sky)
                                    }
                                }
                            }
                        }
                        itemsIndexed(apps, key = { _, app -> app.id }) { index, app ->
                            Reveal(index = index.coerceAtMost(6)) {
                                AppCard(
                                    app = app,
                                    pending = pending[app.id],
                                    onToggle = { vm.toggle(app) },
                                    modifier = Modifier.animateItem(),
                                )
                            }
                        }
                        item(key = "footnote") {
                            Text(
                                "Системные приложения не затрагиваются",
                                style = BbdTypography.labelSmall,
                                color = BbdColors.Dim,
                                modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                            )
                        }
                    }
                }
            }
        }
    }
    LaunchedEffect(messages) {
        messages.collect { text -> onMessage(text) }
    }
}

@Composable
private fun RefreshButton(refreshing: Boolean, onClick: () -> Unit) {
    val transition = rememberInfiniteTransition(label = "refresh-spin")
    val angle by transition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(tween(900, easing = LinearEasing), RepeatMode.Restart),
        label = "refresh-angle",
    )
    IconCircleButton(
        icon = R.drawable.ic_refresh,
        contentDescription = "Обновить список",
        onClick = onClick,
        modifier = Modifier.rotate(if (refreshing) angle else 0f),
    )
}

@Composable
private fun AppCard(
    app: AppInfo,
    pending: FreezePending?,
    onToggle: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val interaction = remember { MutableInteractionSource() }
    val busy = pending != null
    val isError = app.status == "error"
    val isUnfreezing = app.status == "unfreezing" || pending == FreezePending.UNFREEZING
    val frozenLook = app.frozen || app.status == "frozen"
    val frozenAlpha by animateFloatAsState(if (frozenLook) 0.58f else 1f, animationSpec = tween(260), label = "app-saturation")
    val nameColor by animateColorAsState(if (frozenLook) BbdColors.Muted else BbdColors.Ivory, animationSpec = tween(260), label = "app-name")
    val accent = when {
        isError -> BbdColors.Coral
        isUnfreezing -> BbdColors.Amber
        frozenLook -> BbdColors.Sky
        else -> null
    }
    val statusText = statusLine(app)
    val statusColor = when {
        isError -> BbdColors.Coral
        isUnfreezing -> BbdColors.Amber
        frozenLook -> BbdColors.Sky
        else -> BbdColors.Muted
    }
    val bitmap = remember(app.iconBase64) {
        app.iconBase64?.let { b64 ->
            runCatching {
                val bytes = Base64.decode(b64, Base64.DEFAULT)
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap()
            }.getOrNull()
        }
    }

    NightPanel(
        modifier = modifier.fillMaxWidth().bounceClick(interaction, enabled = !busy) { onToggle() },
        shape = RoundedCornerShape(22.dp),
        accent = accent,
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 13.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(modifier = Modifier.size(50.dp), contentAlignment = Alignment.Center) {
                Box(
                    modifier = Modifier
                        .size(48.dp)
                        .clip(RoundedCornerShape(15.dp))
                        .background(Color(0xFF0C1522))
                        .border(1.dp, if (frozenLook) BbdColors.Sky.copy(alpha = 0.35f) else BbdColors.Line, RoundedCornerShape(15.dp)),
                    contentAlignment = Alignment.Center,
                ) {
                    if (bitmap != null) {
                        Image(
                            bitmap = bitmap,
                            contentDescription = null,
                            contentScale = ContentScale.Fit,
                            modifier = Modifier.size(31.dp).graphicsLayer { alpha = frozenAlpha },
                            colorFilter = if (app.frozen) ColorFilter.colorMatrix(ColorMatrix().apply { setToSaturation(0f) }) else null,
                        )
                    } else {
                        Text(
                            text = app.name.take(1).uppercase(),
                            style = BbdTypography.titleLarge,
                            color = BbdColors.Muted.copy(alpha = frozenAlpha),
                        )
                    }
                }
                if (frozenLook) {
                    Box(
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .offset(x = 2.dp, y = 2.dp)
                            .size(20.dp)
                            .clip(CircleShape)
                            .background(BbdColors.Sky)
                            .border(2.dp, BbdColors.Ink2, CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(painterResource(R.drawable.ic_snowflake), contentDescription = null, tint = BbdColors.Ink0, modifier = Modifier.size(11.dp))
                    }
                } else if (isError) {
                    Box(
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .offset(x = 2.dp, y = 2.dp)
                            .size(20.dp)
                            .clip(CircleShape)
                            .background(BbdColors.Coral)
                            .border(2.dp, BbdColors.Ink2, CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(painterResource(R.drawable.ic_error), contentDescription = null, tint = BbdColors.Ink0, modifier = Modifier.size(11.dp))
                    }
                }
            }
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = app.name,
                    style = BbdTypography.titleMedium,
                    color = nameColor,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(3.dp))
                Text(
                    text = statusText,
                    style = BbdTypography.labelSmall.copy(fontSize = 11.5.sp, lineHeight = 14.sp),
                    color = statusColor,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.width(10.dp))
            FreezeToggle(frozen = frozenLook, pending = pending)
        }
    }
}

private fun statusLine(app: AppInfo): String {
    val frozenLike = app.frozen || app.status == "frozen"
    return when {
        app.status == "unfreezing" -> "Размораживается…"
        app.status == "error" -> app.error ?: "Ошибка"
        frozenLike -> "Заморожено" + if (app.rejectedLaunches > 0) " · закрыто запусков: ${app.rejectedLaunches}" else " · запуск закрыт"
        app.pids.size > 1 -> "Активно · процессов ${app.pids.size}"
        else -> "Активно"
    }
}

@Composable
private fun FreezeToggle(frozen: Boolean, pending: FreezePending?) {
    val trackShape = RoundedCornerShape(50)
    val on = frozen || pending == FreezePending.FREEZING
    val track by animateColorAsState(if (on) BbdColors.Sky else Color(0xFF142033), tween(240), label = "toggle-track")
    val knobOffset by animateDpAsState(
        targetValue = if (on) 25.dp else 3.dp,
        animationSpec = spring(dampingRatio = 0.68f, stiffness = 560f),
        label = "toggle-offset",
    )
    Box(
        modifier = Modifier
            .width(54.dp)
            .height(31.dp)
            .clip(trackShape)
            .background(track)
            .border(1.dp, if (on) BbdColors.Sky.copy(alpha = 0.6f) else BbdColors.Line, trackShape),
    ) {
        Box(
            modifier = Modifier
                .offset(x = knobOffset)
                .align(Alignment.CenterStart)
                .size(25.dp)
                .clip(CircleShape)
                .background(if (on) BbdColors.Ink0 else BbdColors.Ivory),
            contentAlignment = Alignment.Center,
        ) {
            if (pending != null) {
                CircularProgressIndicator(
                    modifier = Modifier.size(13.dp),
                    strokeWidth = 2.dp,
                    color = if (on) BbdColors.Sky else BbdColors.Dim,
                )
            } else if (on) {
                Icon(painterResource(R.drawable.ic_snowflake), contentDescription = null, tint = BbdColors.Sky, modifier = Modifier.size(13.dp))
            }
        }
    }
}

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
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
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
import androidx.compose.ui.graphics.lerp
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
import com.byebyedima.mobile.ui.components.AmbientBackground
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.IconCircleButton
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
    val hasFrozenMeta = apps.any { it.frozen }

    AmbientBackground(
        modifier = Modifier.fillMaxSize(),
        accentA = Color(0xFF0EA5E9),
        accentB = Color(0xFF3B82F6),
        accentC = Color(0xFF22D3EE),
    ) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(8.dp))
            ScreenHeader(
                title = "Заморозить",
                onBack = onBack,
                trailing = { RefreshButton(refreshing = refreshing, onClick = { vm.refresh(showSpinner = apps.isEmpty()) }) },
            )
            Spacer(Modifier.height(10.dp))

            when {
                apps.isEmpty() && (loading || connState.status == ConnectionStatus.CONNECTING || connState.status == ConnectionStatus.NOT_CONFIGURED && error == null) -> {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            CircularProgressIndicator(color = Color(0xFF38BDF8), strokeWidth = 3.dp, modifier = Modifier.size(34.dp))
                            Spacer(Modifier.height(14.dp))
                            Text(
                                if (connState.status == ConnectionStatus.NOT_CONFIGURED) "Подключение к компьютеру…" else "Загружаем приложения…",
                                style = BbdTypography.bodyMedium,
                                color = BbdColors.TextSecondary,
                            )
                        }
                    }
                }
                apps.isEmpty() && error != null -> {
                    Column(
                        modifier = Modifier.fillMaxSize().padding(horizontal = 20.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        EmptyState(icon = R.drawable.ic_desktop, title = "Компьютер недоступен", subtitle = error)
                        Spacer(Modifier.height(18.dp))
                        if (connState.status == ConnectionStatus.NOT_CONFIGURED || connState.authLost) {
                            com.byebyedima.mobile.ui.components.GradientButton(
                                text = "Подключить компьютер",
                                onClick = onOpenConnect,
                                gradient = BbdColors.GradFreeze,
                                modifier = Modifier.fillMaxWidth(),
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
                        EmptyState(
                            icon = R.drawable.ic_snowflake,
                            title = "Нет активных приложений",
                            subtitle = "Запустите приложения на компьютере — они появятся в этом списке.",
                        )
                    }
                }
                else -> {
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 6.dp, bottom = 18.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        item(key = "summary") {
                            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(bottom = 4.dp)) {
                                if (connState.status != ConnectionStatus.CONNECTED) {
                                    Text("Нет связи с компьютером · показаны последние данные", style = BbdTypography.labelMedium, color = BbdColors.Warning)
                                } else {
                                    Text("Приложений: ${apps.size}", style = BbdTypography.labelMedium.copy(fontSize = 13.sp), color = BbdColors.TextSecondary)
                                    if (frozenCount > 0) {
                                        Spacer(Modifier.width(8.dp))
                                        Box(
                                            modifier = Modifier
                                                .clip(RoundedCornerShape(50))
                                                .background(Color(0x2638BDF8))
                                                .border(1.dp, Color(0x5538BDF8), RoundedCornerShape(50))
                                                .padding(horizontal = 10.dp, vertical = 4.dp),
                                        ) {
                                            Text("Заморожено: $frozenCount", style = BbdTypography.labelMedium.copy(fontSize = 12.sp), color = Color(0xFF7DD3FC))
                                        }
                                    }
                                }
                            }
                        }
                        items(apps, key = { it.id }) { app ->
                            AppCard(
                                app = app,
                                pending = pending[app.id],
                                onToggle = { vm.toggle(app) },
                                modifier = Modifier.animateItem(),
                            )
                        }
                        if (hasFrozenMeta || apps.isNotEmpty()) {
                            item(key = "footnote") {
                                Row(
                                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 6.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.Center,
                                ) {
                                    Icon(painterResource(R.drawable.ic_shield), contentDescription = null, tint = BbdColors.TextTertiary, modifier = Modifier.size(14.dp))
                                    Spacer(Modifier.width(6.dp))
                                    Text(
                                        "Системные приложения не замораживаются · новые запуски замороженных приложений закрываются",
                                        style = BbdTypography.labelMedium.copy(fontSize = 12.sp),
                                        color = BbdColors.TextTertiary,
                                        textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    // Forward transient errors from the view model to the global snackbar host.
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
    val shape = RoundedCornerShape(24.dp)
    val busy = pending != null
    val isError = app.status == "error"
    val isUnfreezing = app.status == "unfreezing" || pending == FreezePending.UNFREEZING
    val frozenLook = app.frozen || app.status == "frozen"
    val frozenAlpha by animateFloatAsState(if (frozenLook) 0.55f else 1f, animationSpec = tween(260), label = "app-saturation")
    val contentAlpha by animateFloatAsState(if (frozenLook) 0.78f else 1f, animationSpec = tween(260), label = "app-content-alpha")
    val nameColor by animateColorAsState(if (frozenLook) BbdColors.TextSecondary else BbdColors.TextPrimary, animationSpec = tween(260), label = "app-name")
    val borderBrush = when {
        isError -> Brush.linearGradient(listOf(Color(0x99FB7185), Color(0x44FB7185), Color(0x66FB7185)))
        isUnfreezing -> Brush.linearGradient(listOf(Color(0x99FBBF24), Color(0x44F59E0B), Color(0x66FBBF24)))
        frozenLook -> Brush.linearGradient(listOf(Color(0x8C38BDF8), Color(0x333B82F6), Color(0x5538BDF8)))
        else -> Brush.linearGradient(listOf(Color(0x26FFFFFF), Color(0x08FFFFFF)))
    }
    val statusText = statusLine(app)
    val statusColor = when {
        isError -> BbdColors.Danger
        isUnfreezing -> BbdColors.Warning
        frozenLook -> Color(0xFF7DD3FC)
        else -> BbdColors.TextSecondary
    }
    val dotColor = when {
        isError -> BbdColors.Danger
        isUnfreezing -> BbdColors.Warning
        frozenLook -> Color(0xFF67E8F9)
        else -> Color.Transparent
    }
    val bitmap = remember(app.iconBase64) {
        app.iconBase64?.let { b64 ->
            runCatching {
                val bytes = Base64.decode(b64, Base64.DEFAULT)
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap()
            }.getOrNull()
        }
    }

    Box(
        modifier = modifier
            .fillMaxWidth()
            .clip(shape)
            .background(Brush.linearGradient(listOf(Color(0xFF12121D), Color(0xFF0C0C15))))
            .border(if (frozenLook || isError || isUnfreezing) 1.2.dp else 1.dp, borderBrush, shape)
            .bounceClick(interaction, enabled = !busy) { onToggle() },
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 13.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(modifier = Modifier.size(52.dp), contentAlignment = Alignment.Center) {
                Box(
                    modifier = Modifier
                        .size(52.dp)
                        .clip(RoundedCornerShape(16.dp))
                        .background(Color(0x16FFFFFF)),
                    contentAlignment = Alignment.Center,
                ) {
                    if (bitmap != null) {
                        Image(
                            bitmap = bitmap,
                            contentDescription = null,
                            contentScale = ContentScale.Fit,
                            modifier = Modifier
                                .size(34.dp)
                                .graphicsLayer { alpha = frozenAlpha },
                            colorFilter = if (app.frozen) {
                                ColorFilter.colorMatrix(ColorMatrix().apply { setToSaturation(0f) })
                            } else null,
                        )
                    } else {
                        Text(
                            text = app.name.take(1).uppercase(),
                            style = BbdTypography.titleLarge,
                            color = BbdColors.TextSecondary.copy(alpha = frozenAlpha),
                        )
                    }
                }
                if (frozenLook) {
                    Box(
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .offset(x = 3.dp, y = 3.dp)
                            .size(21.dp)
                            .clip(CircleShape)
                            .background(Brush.linearGradient(BbdColors.GradFreeze))
                            .border(2.dp, Color(0xFF0C0C15), CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(painterResource(R.drawable.ic_snowflake), contentDescription = null, tint = Color(0xFF06121A), modifier = Modifier.size(11.dp))
                    }
                } else if (isError) {
                    Box(
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .offset(x = 3.dp, y = 3.dp)
                            .size(21.dp)
                            .clip(CircleShape)
                            .background(BbdColors.Danger)
                            .border(2.dp, Color(0xFF0C0C15), CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(painterResource(R.drawable.ic_error), contentDescription = null, tint = Color(0xFF1B0A0E), modifier = Modifier.size(12.dp))
                    }
                }
            }
            Spacer(Modifier.width(13.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = app.name,
                    style = BbdTypography.titleMedium,
                    color = nameColor,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(4.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (dotColor != Color.Transparent) {
                        Box(Modifier.size(6.dp).clip(CircleShape).background(dotColor))
                        Spacer(Modifier.width(6.dp))
                    }
                    Text(
                        text = statusText,
                        style = BbdTypography.labelMedium.copy(fontSize = 12.sp, lineHeight = 15.sp),
                        color = statusColor,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.graphicsLayer { alpha = contentAlpha },
                    )
                }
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
        app.status == "error" -> "Ошибка: ${app.error ?: "не удалось выполнить действие"}"
        frozenLike -> buildString {
            append("Заморожено · запуск закрыт")
            if (app.rejectedLaunches > 0) append(" · отклонено запусков: ${app.rejectedLaunches}")
        }
        else -> if (app.pids.size > 1) "Активно · процессов: ${app.pids.size}" else "Активно"
    }
}

@Composable
private fun FreezeToggle(frozen: Boolean, pending: FreezePending?) {
    val trackShape = RoundedCornerShape(50)
    val on = frozen || pending == FreezePending.FREEZING
    val knobOffset by animateDpAsState(
        targetValue = if (on) 24.dp else 2.dp,
        animationSpec = spring(dampingRatio = 0.72f, stiffness = 520f),
        label = "toggle-offset",
    )
    Box(
        modifier = Modifier
            .width(54.dp)
            .height(32.dp)
            .clip(trackShape)
            .background(
                if (on) Brush.linearGradient(BbdColors.GradFreeze)
                else Brush.linearGradient(listOf(Color(0x1FFFFFFF), Color(0x12FFFFFF)))
            )
            .border(1.dp, if (on) Color(0x8038BDF8) else Color(0x26FFFFFF), trackShape),
    ) {
        Box(
            modifier = Modifier
                .offset(x = knobOffset)
                .align(Alignment.CenterStart)
                .size(26.dp)
                .clip(CircleShape)
                .background(if (on) Color(0xFF07131C) else Color(0xFFE9E9F6)),
            contentAlignment = Alignment.Center,
        ) {
            if (pending != null) {
                CircularProgressIndicator(
                    modifier = Modifier.size(14.dp),
                    strokeWidth = 2.dp,
                    color = if (on) Color(0xFF67E8F9) else Color(0xFF6B6B85),
                )
            } else if (on) {
                Icon(painterResource(R.drawable.ic_snowflake), contentDescription = null, tint = Color(0xFF67E8F9), modifier = Modifier.size(14.dp))
            }
        }
    }
}

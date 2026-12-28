package com.byebyedima.mobile.ui.screens

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.ChatMessage
import com.byebyedima.mobile.core.StickerPack
import com.byebyedima.mobile.core.formatChatTime
import com.byebyedima.mobile.core.formatCountdownShort
import com.byebyedima.mobile.core.formatTtl
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.IconCircleButton
import com.byebyedima.mobile.ui.components.NightBackground
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.NightTag
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.components.TimeWheelRow
import com.byebyedima.mobile.ui.components.bounceClick
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdMono
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlin.math.roundToInt
import kotlinx.coroutines.delay

/**
 * Chat: text, stickers and photos appear on the PC screen (desktop overlay or
 * ByeByeDima Lock). Message size is relative to the PC screen; TTL is chosen in
 * the preview panel and stored on the PC.
 */
@Composable
fun ChatScreen(
    connState: ConnectionUiState,
    onBack: () -> Unit,
    onOpenConnect: () -> Unit,
    onMessage: (String) -> Unit,
    vm: ChatViewModel = viewModel(),
) {
    val state by vm.state.collectAsStateWithLifecycle()
    val connected = connState.status == ConnectionStatus.CONNECTED
    val lifecycleOwner = LocalLifecycleOwner.current
    val listState = rememberLazyListState()
    var composer by rememberSaveable { mutableStateOf("") }
    var settingsOpen by rememberSaveable { mutableStateOf(true) }
    var stickersOpen by rememberSaveable { mutableStateOf(false) }
    var showTtlPicker by rememberSaveable { mutableStateOf(false) }

    val photoPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) {
            stickersOpen = false
            vm.attachPhoto(uri)
        }
    }

    LaunchedEffect(connected) {
        if (connected) {
            vm.refresh(showSpinner = state.messages.isEmpty())
            lifecycleOwner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                while (true) {
                    delay(1300)
                    vm.refresh()
                }
            }
        }
    }
    LaunchedEffect(state.messages.size) {
        if (state.messages.isNotEmpty()) {
            runCatching { listState.animateScrollToItem(state.messages.size - 1) }
        }
    }
    LaunchedEffect(state.photoDraft) {
        if (state.photoDraft != null) stickersOpen = false
    }

    val canSend = connected && !state.sending && (composer.trim().isNotEmpty() || state.photoDraft != null)
    val doSend = {
        if (canSend) {
            val wasPhoto = state.photoDraft != null
            val text = composer.trim()
            vm.sendCurrent(text) {
                composer = ""
                stickersOpen = false
                onMessage(if (wasPhoto) "Фото отправлено" else "Отправлено")
            }
        }
    }

    NightBackground(modifier = Modifier.fillMaxSize(), accent = BbdColors.Amber, showMoon = false) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().imePadding()) {
            Spacer(Modifier.height(4.dp))
            ScreenHeader(
                title = "Чат",
                onBack = onBack,
                trailing = {
                    Row(
                        modifier = Modifier
                            .clip(RoundedCornerShape(11.dp))
                            .background(Color(0xFF101927).copy(alpha = 0.72f))
                            .border(1.dp, BbdColors.Line, RoundedCornerShape(11.dp))
                            .padding(horizontal = 9.dp, vertical = 7.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        StatusDot(if (connected) BbdColors.Mint else BbdColors.Coral, size = 6.dp, pulsing = !connected)
                        Spacer(Modifier.width(4.dp))
                        Text(
                            text = if (connected) "на связи" else "офлайн",
                            style = BbdTypography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                            color = if (connected) BbdColors.Mint else BbdColors.Coral,
                        )
                    }
                },
            )
            Spacer(Modifier.height(8.dp))

            ChatPreviewPanel(
                state = state,
                previewText = composer.trim(),
                settingsOpen = settingsOpen,
                onToggleSettings = { settingsOpen = !settingsOpen },
                onScaleChange = { vm.setTextScale(it) },
                onTtlClick = { showTtlPicker = true },
                modifier = Modifier.padding(horizontal = 18.dp),
            )
            Spacer(Modifier.height(8.dp))

            Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                when {
                    state.messages.isEmpty() && !connected -> {
                        Column(
                            modifier = Modifier.fillMaxSize().padding(horizontal = 24.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center,
                        ) {
                            Image(
                                painterResource(R.drawable.sticker_cloud),
                                contentDescription = null,
                                modifier = Modifier.size(104.dp),
                            )
                            Spacer(Modifier.height(10.dp))
                            Text("Нет связи с компьютером", style = BbdTypography.titleMedium, color = BbdColors.Ivory)
                            Spacer(Modifier.height(4.dp))
                            Text(
                                "Подключите ПК, чтобы писать на его экран.",
                                style = BbdTypography.bodySmall,
                                color = BbdColors.Muted,
                                textAlign = TextAlign.Center,
                            )
                            Spacer(Modifier.height(16.dp))
                            GradientButton(
                                text = "Подключить компьютер",
                                onClick = onOpenConnect,
                                gradient = BbdColors.GradChat,
                                modifier = Modifier.fillMaxWidth(),
                                icon = R.drawable.ic_wifi,
                            )
                        }
                    }
                    state.messages.isEmpty() && state.loading && !state.loadedOnce -> {
                        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                            CircularProgressIndicator(color = BbdColors.Amber, strokeWidth = 2.5.dp, modifier = Modifier.size(28.dp))
                        }
                    }
                    state.messages.isEmpty() -> {
                        Column(
                            modifier = Modifier.fillMaxSize().padding(horizontal = 24.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center,
                        ) {
                            Image(
                                painterResource(R.drawable.sticker_moon),
                                contentDescription = null,
                                modifier = Modifier.size(112.dp),
                            )
                            Spacer(Modifier.height(12.dp))
                            Text("Пусто.", style = BbdTypography.titleMedium, color = BbdColors.Ivory)
                            Spacer(Modifier.height(4.dp))
                            Text(
                                "Текст, стикер или фото — сразу на экран ПК.",
                                style = BbdTypography.bodySmall,
                                color = BbdColors.Muted,
                                textAlign = TextAlign.Center,
                            )
                        }
                    }
                    else -> {
                        LazyColumn(
                            state = listState,
                            modifier = Modifier.fillMaxSize(),
                            contentPadding = PaddingValues(start = 18.dp, end = 18.dp, top = 4.dp, bottom = 10.dp),
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            items(state.messages, key = { it.id }) { msg ->
                                ChatMessageCard(
                                    msg = msg,
                                    connected = connected,
                                    vm = vm,
                                    modifier = Modifier.animateItem(
                                        fadeInSpec = tween(260),
                                        placementSpec = spring(dampingRatio = 0.82f, stiffness = 420f),
                                        fadeOutSpec = tween(160),
                                    ),
                                )
                            }
                        }
                    }
                }
            }

            AnimatedVisibility(
                visible = !connected && state.messages.isNotEmpty(),
                enter = fadeIn() + expandVertically(),
                exit = fadeOut() + shrinkVertically(),
            ) {
                Text(
                    text = "Нет связи · показаны последние сообщения",
                    style = BbdTypography.labelSmall,
                    color = BbdColors.Amber,
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 3.dp),
                )
            }
            if (state.sendError != null) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 3.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(painterResource(R.drawable.ic_error), contentDescription = null, tint = BbdColors.Coral, modifier = Modifier.size(14.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(
                        text = state.sendError ?: "",
                        style = BbdTypography.labelMedium,
                        color = BbdColors.Coral,
                        modifier = Modifier.weight(1f),
                    )
                    Text(
                        text = "×",
                        style = BbdTypography.titleMedium,
                        color = BbdColors.Muted,
                        modifier = Modifier.clickable { vm.clearSendError() }.padding(horizontal = 6.dp),
                    )
                }
            }

            // Sticker tray
            AnimatedVisibility(
                visible = stickersOpen,
                enter = fadeIn(tween(180)) + expandVertically(spring(dampingRatio = 0.85f, stiffness = 380f)),
                exit = fadeOut(tween(140)) + shrinkVertically(tween(180)),
            ) {
                NightPanel(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 4.dp),
                    shape = RoundedCornerShape(22.dp),
                    accent = BbdColors.Amber,
                ) {
                    Column(Modifier.padding(horizontal = 10.dp, vertical = 9.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("Стикеры", style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.Ivory)
                            Spacer(Modifier.weight(1f))
                            Text("нажмите — сразу на ПК", style = BbdTypography.labelSmall, color = BbdColors.Dim)
                        }
                        Spacer(Modifier.height(6.dp))
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            items(StickerPack.names) { name ->
                                val interaction = remember { MutableInteractionSource() }
                                Box(
                                    modifier = Modifier
                                        .size(70.dp)
                                        .clip(RoundedCornerShape(17.dp))
                                        .background(BbdColors.Ink1.copy(alpha = 0.78f))
                                        .border(1.dp, BbdColors.Line, RoundedCornerShape(17.dp))
                                        .bounceClick(interaction, enabled = connected && !state.sending) {
                                            vm.sendSticker(name) {
                                                stickersOpen = false
                                                onMessage("Стикер отправлен")
                                            }
                                        },
                                    contentAlignment = Alignment.Center,
                                ) {
                                    Image(
                                        painterResource(StickerPack.res(name)),
                                        contentDescription = StickerPack.timerLabel(name),
                                        modifier = Modifier.size(58.dp),
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // Picked photo strip
            AnimatedVisibility(
                visible = state.photoDraft != null,
                enter = fadeIn(tween(180)) + expandVertically(spring(dampingRatio = 0.85f, stiffness = 420f)),
                exit = fadeOut(tween(140)) + shrinkVertically(tween(180)),
            ) {
                val draft = state.photoDraft
                if (draft != null) {
                    NightPanel(
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 4.dp),
                        shape = RoundedCornerShape(18.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth().padding(8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Image(
                                bitmap = draft.bitmap,
                                contentDescription = "Выбранное фото",
                                contentScale = ContentScale.Crop,
                                modifier = Modifier.size(54.dp).clip(RoundedCornerShape(12.dp)),
                            )
                            Spacer(Modifier.width(10.dp))
                            Column(Modifier.weight(1f)) {
                                Text("Фото", style = BbdTypography.titleSmall, color = BbdColors.Ivory)
                                Text(
                                    "${draft.width}×${draft.height} · ${draft.sizeLabel}",
                                    style = BbdTypography.labelSmall.copy(fontFamily = BbdMono),
                                    color = BbdColors.Muted,
                                )
                            }
                            IconCircleButton(
                                icon = R.drawable.ic_close,
                                contentDescription = "Убрать фото",
                                onClick = { vm.removePhoto() },
                                size = 34.dp,
                            )
                        }
                    }
                }
            }

            // Composer
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 8.dp),
                verticalAlignment = Alignment.Bottom,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                IconCircleButton(
                    icon = if (stickersOpen) R.drawable.ic_close else R.drawable.ic_sticker,
                    contentDescription = "Стикеры",
                    onClick = { stickersOpen = !stickersOpen },
                    size = 46.dp,
                    tint = if (stickersOpen) BbdColors.Amber else BbdColors.Ivory,
                )
                IconCircleButton(
                    icon = R.drawable.ic_photo,
                    contentDescription = "Фото",
                    onClick = {
                        photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                    },
                    size = 46.dp,
                    enabled = connected && !state.attaching && !state.sending,
                    tint = if (state.attaching) BbdColors.Amber else BbdColors.Ivory,
                )
                ChatInputField(
                    value = composer,
                    onValueChange = { composer = it.take(600); vm.clearSendError() },
                    placeholder = if (state.photoDraft != null) "Подпись…" else "На экран ПК…",
                    onSend = doSend,
                    modifier = Modifier.weight(1f),
                )
                val sendInteraction = remember { MutableInteractionSource() }
                val sendScale by animateFloatAsState(if (canSend) 1f else 0.96f, label = "send-scale")
                Box(
                    modifier = Modifier
                        .size(50.dp)
                        .graphicsLayer { scaleX = sendScale; scaleY = sendScale }
                        .clip(RoundedCornerShape(17.dp))
                        .background(
                            if (canSend) Brush.verticalGradient(BbdColors.GradChat)
                            else SolidColor(Color(0xFF132033))
                        )
                        .border(1.dp, if (canSend) BbdColors.Ivory.copy(alpha = 0.32f) else BbdColors.Line, RoundedCornerShape(17.dp))
                        .bounceClick(sendInteraction, enabled = canSend) { doSend() },
                    contentAlignment = Alignment.Center,
                ) {
                    if (state.sending) {
                        CircularProgressIndicator(color = BbdColors.Amber, strokeWidth = 2.4.dp, modifier = Modifier.size(20.dp))
                    } else {
                        Icon(
                            painterResource(R.drawable.ic_send),
                            contentDescription = "Отправить",
                            tint = if (canSend) BbdColors.Ink0 else BbdColors.Dim,
                            modifier = Modifier.size(22.dp),
                        )
                    }
                }
            }
        }
    }

    if (showTtlPicker) {
        TtlPickerDialog(
            currentTtl = state.ttlSec,
            onDismiss = { showTtlPicker = false },
            onApply = { ttl ->
                vm.setTtl(ttl)
                showTtlPicker = false
            },
        )
    }
}

// ---------------------------------------------------------------------------
// Preview panel: PC screen mock + text scale slider + TTL button
// ---------------------------------------------------------------------------

@Composable
private fun ChatPreviewPanel(
    state: ChatUiState,
    previewText: String,
    settingsOpen: Boolean,
    onToggleSettings: () -> Unit,
    onScaleChange: (Float) -> Unit,
    onTtlClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    NightPanel(modifier = modifier.fillMaxWidth(), shape = RoundedCornerShape(24.dp), accent = BbdColors.Amber) {
        Column(Modifier.padding(horizontal = 13.dp, vertical = 10.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth().clickable(onClick = onToggleSettings),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(painterResource(R.drawable.ic_desktop), contentDescription = null, tint = BbdColors.Amber, modifier = Modifier.size(15.dp))
                Spacer(Modifier.width(7.dp))
                Text("Экран ПК", style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.Ivory)
                Spacer(Modifier.weight(1f))
                Text(
                    "${(state.textScale * 100).roundToInt()}% · ${formatTtl(state.ttlSec)}",
                    style = BbdTypography.labelSmall.copy(fontFamily = BbdMono, fontWeight = FontWeight.SemiBold),
                    color = BbdColors.Amber,
                )
                Spacer(Modifier.width(8.dp))
                Icon(
                    painterResource(R.drawable.ic_chevron),
                    contentDescription = if (settingsOpen) "Свернуть превью" else "Показать настройки",
                    tint = BbdColors.Muted,
                    modifier = Modifier.size(17.dp).rotate(if (settingsOpen) 90f else 0f),
                )
            }
            AnimatedVisibility(
                visible = settingsOpen,
                enter = fadeIn(tween(200)) + expandVertically(spring(dampingRatio = 0.86f, stiffness = 380f)),
                exit = fadeOut(tween(150)) + shrinkVertically(tween(180)),
            ) {
                Column {
                    Spacer(Modifier.height(9.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        PcScreenPreview(
                            state = state,
                            previewText = previewText,
                            modifier = Modifier.weight(1.08f).aspectRatio(1.62f),
                        )
                        Spacer(Modifier.width(11.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text("Размер", style = BbdTypography.labelSmall, color = BbdColors.Muted)
                                Spacer(Modifier.weight(1f))
                                Text(
                                    "${(state.textScale * 100).roundToInt()}%",
                                    style = BbdTypography.labelSmall.copy(fontFamily = BbdMono, fontWeight = FontWeight.Bold),
                                    color = BbdColors.Amber,
                                )
                            }
                            Slider(
                                value = state.textScale.coerceIn(0.6f, 1.8f),
                                onValueChange = { onScaleChange(it) },
                                valueRange = 0.6f..1.8f,
                                modifier = Modifier.fillMaxWidth().height(30.dp),
                                colors = SliderDefaults.colors(
                                    thumbColor = BbdColors.Amber,
                                    activeTrackColor = BbdColors.Amber,
                                    inactiveTrackColor = BbdColors.Line,
                                    activeTickColor = Color.Transparent,
                                    inactiveTickColor = Color.Transparent,
                                ),
                            )
                            Spacer(Modifier.height(3.dp))
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(12.dp))
                                    .background(Color(0xFF0C1522))
                                    .border(1.dp, BbdColors.Line, RoundedCornerShape(12.dp))
                                    .clickable(onClick = onTtlClick)
                                    .padding(horizontal = 9.dp, vertical = 7.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(painterResource(R.drawable.ic_timer), contentDescription = null, tint = BbdColors.Amber, modifier = Modifier.size(16.dp))
                                Spacer(Modifier.width(7.dp))
                                Column(Modifier.weight(1f)) {
                                    Text("Исчезнет через", style = BbdTypography.labelSmall.copy(fontSize = 10.sp), color = BbdColors.Dim)
                                    Text(
                                        formatTtl(state.ttlSec),
                                        style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold, fontFamily = BbdMono),
                                        color = BbdColors.Ivory,
                                        maxLines = 1,
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

/** Tiny live mock of the PC lock screen showing the real text scale and pending media. */
@Composable
private fun PcScreenPreview(
    state: ChatUiState,
    previewText: String,
    modifier: Modifier = Modifier,
) {
    val shape = RoundedCornerShape(10.dp)
    Box(
        modifier = modifier
            .clip(shape)
            .background(Brush.verticalGradient(listOf(Color(0xFF0B1320), Color(0xFF05080E))))
            .border(1.dp, BbdColors.Line, shape),
    ) {
        Canvas(Modifier.matchParentSize()) {
            val w = size.width
            val h = size.height
            val cx = w * 0.30f
            val cy = h * 0.62f
            val r = h * 0.27f
            // Dial + progress arc
            drawCircle(BbdColors.Line.copy(alpha = 0.85f), radius = r, center = Offset(cx, cy), style = Stroke(1.4f * density))
            drawArc(
                color = BbdColors.Amber,
                startAngle = -90f,
                sweepAngle = 118f,
                useCenter = false,
                topLeft = Offset(cx - r, cy - r),
                size = androidx.compose.ui.geometry.Size(r * 2, r * 2),
                style = Stroke(2f * density),
            )
            drawCircle(BbdColors.AmberHi, radius = 1.8f * density, center = Offset(cx + 0.62f * r, cy - 0.78f * r))
            // Clock ticks in the middle of the dial
            drawLine(BbdColors.Ivory.copy(alpha = 0.75f), Offset(cx - r * 0.34f, cy), Offset(cx + r * 0.34f, cy), strokeWidth = 2f * density)
            drawLine(BbdColors.Ivory.copy(alpha = 0.75f), Offset(cx, cy - r * 0.34f), Offset(cx, cy + r * 0.34f), strokeWidth = 2f * density)
            // Crescent moon top right
            val mx = w * 0.87f
            val my = h * 0.15f
            val mr = 3.6f * density
            drawCircle(BbdColors.Ivory.copy(alpha = 0.9f), radius = mr, center = Offset(mx, my))
            drawCircle(Color(0xFF08101B), radius = mr * 0.86f, center = Offset(mx + mr * 0.55f, my - mr * 0.28f))
            // Sparse stars
            drawCircle(BbdColors.Ivory.copy(alpha = 0.4f), radius = 0.8f * density, center = Offset(w * 0.14f, h * 0.2f))
            drawCircle(BbdColors.Ivory.copy(alpha = 0.28f), radius = 0.7f * density, center = Offset(w * 0.56f, h * 0.16f))
            drawCircle(BbdColors.Amber.copy(alpha = 0.5f), radius = 0.8f * density, center = Offset(w * 0.73f, h * 0.78f))
        }
        // Message preview with live scale.
        val draft = state.photoDraft
        when {
            draft != null -> Column(
                modifier = Modifier.align(Alignment.TopStart).padding(start = 7.dp, top = 7.dp).width(104.dp),
            ) {
                Image(
                    bitmap = draft.bitmap,
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.width(78.dp).height(46.dp).clip(RoundedCornerShape(5.dp)).border(1.dp, BbdColors.Line, RoundedCornerShape(5.dp)),
                )
                if (previewText.isNotEmpty()) {
                    Spacer(Modifier.height(3.dp))
                    Text(
                        text = previewText,
                        style = BbdTypography.labelSmall.copy(
                            fontWeight = FontWeight.Bold,
                            fontSize = (7.5f * state.textScale).sp,
                            lineHeight = (9.5f * state.textScale).sp,
                        ),
                        color = BbdColors.Ivory,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            else -> {
                val sample = previewText.ifEmpty { "Дима, пора спать." }
                Text(
                    text = sample,
                    style = BbdTypography.titleSmall.copy(
                        fontWeight = FontWeight.Bold,
                        fontSize = (9.5f * state.textScale).sp,
                        lineHeight = (12.5f * state.textScale).sp,
                        letterSpacing = 0.sp,
                    ),
                    color = if (previewText.isEmpty()) BbdColors.Ivory.copy(alpha = 0.55f) else BbdColors.Ivory,
                    maxLines = 3,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.align(Alignment.TopStart).padding(start = 8.dp, top = 7.dp, end = 46.dp),
                )
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Message card
// ---------------------------------------------------------------------------

@Composable
private fun ChatMessageCard(
    msg: ChatMessage,
    connected: Boolean,
    vm: ChatViewModel,
    modifier: Modifier = Modifier,
) {
    val shown = msg.status == "shown"
    val shape = RoundedCornerShape(topStart = 22.dp, topEnd = 22.dp, bottomStart = 22.dp, bottomEnd = 8.dp)
    Column(modifier = modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
        Column(
            modifier = Modifier
                .widthIn(max = 304.dp)
                .clip(shape)
                .background(Brush.verticalGradient(listOf(Color(0xFF1A2639), Color(0xFF101A29))))
                .border(1.dp, if (shown) BbdColors.Amber.copy(alpha = 0.38f) else BbdColors.Line, shape)
                .padding(horizontal = 13.dp, vertical = 11.dp),
        ) {
            when (msg.kind) {
                "sticker" -> {
                    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
                        Image(
                            painterResource(StickerPack.res(msg.sticker)),
                            contentDescription = "Стикер",
                            modifier = Modifier.size(122.dp),
                        )
                        if (msg.text.isNotBlank()) {
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = msg.text,
                                style = BbdTypography.bodyMedium.copy(
                                    fontWeight = FontWeight.SemiBold,
                                    fontSize = (14.5 * msg.textScale.coerceIn(0.75, 1.45)).sp,
                                    lineHeight = (19.5 * msg.textScale.coerceIn(0.75, 1.45)).sp,
                                ),
                                color = BbdColors.Ivory,
                                textAlign = TextAlign.Center,
                            )
                        }
                    }
                }
                "photo" -> {
                    ChatPhoto(msg = msg, connected = connected, vm = vm)
                    if (msg.text.isNotBlank()) {
                        Spacer(Modifier.height(9.dp))
                        Text(
                            text = msg.text,
                            style = BbdTypography.bodyMedium.copy(
                                fontWeight = FontWeight.Medium,
                                fontSize = (14.5 * msg.textScale.coerceIn(0.75, 1.45)).sp,
                                lineHeight = (19.5 * msg.textScale.coerceIn(0.75, 1.45)).sp,
                            ),
                            color = BbdColors.Ivory,
                        )
                    }
                }
                else -> {
                    val scale = msg.textScale.coerceIn(0.6, 1.8).toFloat()
                    Text(
                        text = msg.text,
                        style = BbdTypography.bodyLarge.copy(
                            fontWeight = FontWeight.Medium,
                            fontSize = (15.5f * scale).sp,
                            lineHeight = (20.5f * scale).sp,
                        ),
                        color = BbdColors.Ivory,
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(formatChatTime(msg.createdAt), style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Dim)
                Spacer(Modifier.width(7.dp))
                Icon(
                    painterResource(if (shown) R.drawable.ic_check else R.drawable.ic_clock),
                    contentDescription = null,
                    tint = if (shown) BbdColors.Mint else BbdColors.Sky,
                    modifier = Modifier.size(13.dp),
                )
                Spacer(Modifier.width(4.dp))
                Text(
                    text = if (shown) "на экране" else "доставлено",
                    style = BbdTypography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                    color = if (shown) BbdColors.Mint else BbdColors.Sky,
                )
                Spacer(Modifier.weight(1f))
                TtlLabel(msg)
            }
        }
    }
}

@Composable
private fun TtlLabel(msg: ChatMessage) {
    val shown = msg.status == "shown"
    var nowSec by remember(msg.id) { mutableStateOf(System.currentTimeMillis() / 1000.0) }
    LaunchedEffect(msg.id, shown) {
        if (shown) {
            while (true) {
                nowSec = System.currentTimeMillis() / 1000.0
                delay(1000)
            }
        }
    }
    if (shown && msg.shownAt != null) {
        val left = (msg.shownAt + msg.ttlSec - nowSec).toLong()
        if (left > 0) {
            Text(
                text = "ещё ${formatCountdownShort(left)}",
                style = BbdTypography.labelSmall.copy(fontFamily = BbdMono, fontWeight = FontWeight.SemiBold),
                color = BbdColors.Amber,
            )
        } else {
            Text("скрыто", style = BbdTypography.labelSmall, color = BbdColors.Dim)
        }
    } else {
        Text(
            text = formatTtl(msg.ttlSec),
            style = BbdTypography.labelSmall.copy(fontFamily = BbdMono),
            color = BbdColors.Dim,
        )
    }
}

@Composable
private fun ChatPhoto(msg: ChatMessage, connected: Boolean, vm: ChatViewModel) {
    val bitmap by produceState<ImageBitmap?>(initialValue = null, msg.id, connected) {
        if (connected && msg.hasImage) {
            value = vm.loadPhoto(msg)
        }
    }
    val bmp = bitmap
    if (bmp != null) {
        val ratio = bmp.width.toFloat() / bmp.height.toFloat()
        val height = (240f / ratio.coerceIn(0.55f, 2.2f)).coerceIn(108f, 258f)
        Image(
            bitmap = bmp,
            contentDescription = "Фото",
            contentScale = ContentScale.Crop,
            modifier = Modifier
                .width(240.dp)
                .height(height.dp)
                .clip(RoundedCornerShape(14.dp))
                .border(1.dp, BbdColors.Line, RoundedCornerShape(14.dp)),
        )
    } else {
        Box(
            modifier = Modifier
                .width(240.dp)
                .height(150.dp)
                .clip(RoundedCornerShape(14.dp))
                .background(Color(0xFF0B1320))
                .border(1.dp, BbdColors.Line, RoundedCornerShape(14.dp)),
            contentAlignment = Alignment.Center,
        ) {
            if (connected) {
                CircularProgressIndicator(color = BbdColors.Amber, strokeWidth = 2.dp, modifier = Modifier.size(22.dp))
            } else {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(painterResource(R.drawable.ic_photo), contentDescription = null, tint = BbdColors.Dim, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Фото", style = BbdTypography.labelMedium, color = BbdColors.Muted)
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Input + TTL picker
// ---------------------------------------------------------------------------

@Composable
private fun ChatInputField(
    value: String,
    onValueChange: (String) -> Unit,
    placeholder: String,
    onSend: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val interaction = remember { MutableInteractionSource() }
    val focused by interaction.collectIsFocusedAsState()
    val shape = RoundedCornerShape(20.dp)
    Box(
        modifier = modifier
            .heightIn(min = 48.dp, max = 118.dp)
            .clip(shape)
            .background(Color(0xFF101A29))
            .border(1.dp, if (focused) BbdColors.Amber.copy(alpha = 0.55f) else BbdColors.Line, shape)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        contentAlignment = Alignment.CenterStart,
    ) {
        if (value.isEmpty()) {
            Text(placeholder, style = BbdTypography.bodyMedium, color = BbdColors.Dim, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        BasicTextField(
            value = value,
            onValueChange = onValueChange,
            textStyle = BbdTypography.bodyMedium.copy(color = BbdColors.Ivory),
            cursorBrush = SolidColor(BbdColors.Amber),
            maxLines = 4,
            keyboardOptions = KeyboardOptions(
                capitalization = KeyboardCapitalization.Sentences,
                imeAction = ImeAction.Send,
            ),
            keyboardActions = KeyboardActions(onSend = { onSend() }),
            interactionSource = interaction,
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

@Composable
private fun TtlQuickButton(label: String, selected: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(12.dp)
    val interaction = remember { MutableInteractionSource() }
    Box(
        modifier = modifier
            .height(40.dp)
            .clip(shape)
            .background(if (selected) BbdColors.Amber.copy(alpha = 0.16f) else Color(0xFF0C1522))
            .border(1.dp, if (selected) BbdColors.Amber.copy(alpha = 0.65f) else BbdColors.Line, shape)
            .bounceClick(interaction, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = BbdTypography.labelMedium.copy(fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium, fontFamily = BbdMono),
            color = if (selected) BbdColors.Amber else BbdColors.Ivory,
        )
    }
}

@Composable
private fun TtlPickerDialog(
    currentTtl: Double,
    onDismiss: () -> Unit,
    onApply: (Double) -> Unit,
) {
    var h by remember(currentTtl) { mutableStateOf((currentTtl.toLong() / 3600).toInt().coerceIn(0, 23)) }
    var m by remember(currentTtl) { mutableStateOf(((currentTtl.toLong() % 3600) / 60).toInt().coerceIn(0, 59)) }
    var s by remember(currentTtl) { mutableStateOf((currentTtl.toLong() % 60).toInt().coerceIn(0, 59)) }
    val total = (h * 3600 + m * 60 + s).toDouble()
    val valid = total in 5.0..86399.0
    val quick = listOf(15.0 to "15 сек", 60.0 to "1 мин", 300.0 to "5 мин", 900.0 to "15 мин", 3600.0 to "1 ч", 21600.0 to "6 ч")

    Dialog(onDismissRequest = onDismiss) {
        NightPanel(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp),
            shape = RoundedCornerShape(28.dp),
            accent = BbdColors.Amber,
        ) {
            Column(Modifier.padding(horizontal = 18.dp, vertical = 18.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Время на экране", style = BbdTypography.headlineMedium.copy(fontSize = 28.sp, lineHeight = 32.sp), color = BbdColors.Ivory)
                        Text("Сообщение исчезнет с ПК через…", style = BbdTypography.labelSmall, color = BbdColors.Muted)
                    }
                    IconCircleButton(icon = R.drawable.ic_close, contentDescription = "Закрыть", onClick = onDismiss, size = 36.dp)
                }
                Spacer(Modifier.height(14.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    quick.take(3).forEach { (sec, label) ->
                        TtlQuickButton(label, kotlin.math.abs(currentTtl - sec) < 0.5, { onApply(sec) }, Modifier.weight(1f))
                    }
                }
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    quick.drop(3).forEach { (sec, label) ->
                        TtlQuickButton(label, kotlin.math.abs(currentTtl - sec) < 0.5, { onApply(sec) }, Modifier.weight(1f))
                    }
                }
                Spacer(Modifier.height(16.dp))
                Text("Своё время", style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.Ivory)
                Spacer(Modifier.height(6.dp))
                TimeWheelRow(
                    hours = h,
                    minutes = m,
                    seconds = s,
                    onHours = { h = it },
                    onMinutes = { m = it },
                    onSeconds = { s = it },
                    accent = BbdColors.Amber,
                )
                Spacer(Modifier.height(6.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = if (valid) "Через ${formatTtl(total)}" else "От 5 секунд",
                        style = BbdTypography.labelMedium.copy(fontFamily = BbdMono, fontWeight = FontWeight.SemiBold),
                        color = if (valid) BbdColors.Amber else BbdColors.Coral,
                        modifier = Modifier.weight(1f),
                    )
                    Spacer(Modifier.width(12.dp))
                    GradientButton(
                        text = "Готово",
                        onClick = { if (valid) onApply(total) },
                        gradient = BbdColors.GradChat,
                        enabled = valid,
                        modifier = Modifier.width(132.dp),
                        height = 48.dp,
                    )
                }
            }
        }
    }
}

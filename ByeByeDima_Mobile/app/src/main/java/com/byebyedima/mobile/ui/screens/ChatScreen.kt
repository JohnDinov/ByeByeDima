package com.byebyedima.mobile.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.ChatMessage
import com.byebyedima.mobile.core.formatChatTime
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.components.AmbientBackground
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlinx.coroutines.delay

/** Chat section: arbitrary text messages shown on the PC desktop or lock screen for 120 s each. */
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

    AmbientBackground(
        modifier = Modifier.fillMaxSize(),
        accentA = Color(0xFF8B5CF6),
        accentB = Color(0xFFC026D3),
        accentC = Color(0xFF38BDF8),
    ) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().imePadding()) {
            Spacer(Modifier.height(6.dp))
            ScreenHeader(
                title = "Чат",
                onBack = onBack,
                trailing = {
                    Row(
                        modifier = Modifier
                            .clip(RoundedCornerShape(50))
                            .background(Color(0x14FFFFFF))
                            .padding(horizontal = 10.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(
                            Modifier.size(7.dp).clip(CircleShape).background(
                                if (connected) BbdColors.Success else BbdColors.Warning
                            )
                        )
                        Spacer(Modifier.width(6.dp))
                        Text(
                            text = if (connected) "на связи" else "офлайн",
                            style = BbdTypography.labelMedium,
                            color = if (connected) BbdColors.Success else BbdColors.Warning,
                        )
                    }
                },
            )
            Spacer(Modifier.height(6.dp))
            Row(modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(painterResource(R.drawable.ic_sparkle), contentDescription = null, tint = Color(0xFFF0ABFC), modifier = Modifier.size(14.dp))
                Spacer(Modifier.width(6.dp))
                Text(
                    text = "Сообщения появляются на экране компьютера на 120 секунд. Можно отправлять любое количество сообщений.",
                    style = BbdTypography.labelMedium.copy(fontSize = 12.sp, lineHeight = 16.sp),
                    color = BbdColors.TextSecondary,
                )
            }
            Spacer(Modifier.height(10.dp))

            when {
                state.messages.isEmpty() && !connected -> {
                    Column(
                        modifier = Modifier.weight(1f).fillMaxWidth().padding(horizontal = 20.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        EmptyState(
                            icon = R.drawable.ic_chat,
                            title = "Нет связи с компьютером",
                            subtitle = "Подключите компьютер, чтобы отправлять сообщения на его экран.",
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
                state.messages.isEmpty() && state.loading -> {
                    Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = Color(0xFFC084FC), strokeWidth = 3.dp, modifier = Modifier.size(32.dp))
                    }
                }
                state.messages.isEmpty() -> {
                    Box(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 20.dp), contentAlignment = Alignment.Center) {
                        EmptyState(
                            icon = R.drawable.ic_chat,
                            title = "Сообщений пока нет",
                            subtitle = "Напишите что-нибудь — сообщение сразу появится на экране ПК (или на экране блокировки ByeByeDima Lock) и будет видно 120 секунд.",
                        )
                    }
                }
                else -> {
                    LazyColumn(
                        state = listState,
                        modifier = Modifier.weight(1f).fillMaxWidth(),
                        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 8.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        items(state.messages, key = { it.id }) { msg ->
                            ChatBubble(msg)
                        }
                    }
                }
            }

            if (!connected && state.messages.isNotEmpty()) {
                Text(
                    text = "Нет связи с компьютером · показаны последние сообщения",
                    style = BbdTypography.labelMedium,
                    color = BbdColors.Warning,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 4.dp),
                )
            }
            if (state.sendError != null) {
                Text(
                    text = state.sendError ?: "",
                    style = BbdTypography.labelMedium,
                    color = BbdColors.Danger,
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 4.dp),
                )
            }

            // ---- Composer -----------------------------------------------------
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 8.dp),
                verticalAlignment = Alignment.Bottom,
                horizontalArrangement = Arrangement.spacedBy(9.dp),
            ) {
                OutlinedTextField(
                    value = composer,
                    onValueChange = { composer = it.take(600); vm.clearSendError() },
                    modifier = Modifier.weight(1f),
                    placeholder = { Text("Сообщение для Димы…") },
                    maxLines = 4,
                    shape = RoundedCornerShape(22.dp),
                    colors = chatFieldColors(),
                    supportingText = {
                        Text(
                            text = "${composer.length}/600",
                            style = BbdTypography.labelSmall,
                            color = BbdColors.TextTertiary,
                        )
                    },
                )
                val canSend = connected && composer.trim().isNotEmpty() && !state.sending
                Box(
                    modifier = Modifier
                        .padding(bottom = 18.dp)
                        .size(54.dp)
                        .clip(CircleShape)
                        .background(
                            if (canSend) Brush.linearGradient(BbdColors.GradChat)
                            else Brush.linearGradient(listOf(Color(0x22FFFFFF), Color(0x11FFFFFF)))
                        )
                        .border(1.dp, if (canSend) Color(0x66F0ABFC) else Color(0x1FFFFFFF), CircleShape)
                        .clickable(enabled = canSend) {
                            val text = composer.trim()
                            vm.send(text) {
                                composer = ""
                                onMessage("Сообщение отправлено")
                            }
                        },
                    contentAlignment = Alignment.Center,
                ) {
                    if (state.sending) {
                        CircularProgressIndicator(color = Color(0xFF0B0B14), strokeWidth = 2.5.dp, modifier = Modifier.size(22.dp))
                    } else {
                        Icon(
                            painterResource(R.drawable.ic_play),
                            contentDescription = "Отправить",
                            tint = if (canSend) Color(0xFF0B0B14) else BbdColors.TextTertiary,
                            modifier = Modifier.size(24.dp),
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun ChatBubble(msg: ChatMessage) {
    val shown = msg.status == "shown"
    Column(modifier = Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
        Box(
            modifier = Modifier
                .widthIn(max = 310.dp)
                .clip(RoundedCornerShape(topStart = 22.dp, topEnd = 22.dp, bottomStart = 22.dp, bottomEnd = 7.dp))
                .background(
                    Brush.linearGradient(
                        if (shown) listOf(Color(0xFF6D4DFF), Color(0xFF4F46E5), Color(0xFF2563EB))
                        else listOf(Color(0xFF3B2A78), Color(0xFF2A2358))
                    )
                )
                .border(
                    1.dp,
                    Brush.linearGradient(listOf(Color(0x55FFFFFF), Color(0x14FFFFFF))),
                    RoundedCornerShape(topStart = 22.dp, topEnd = 22.dp, bottomStart = 22.dp, bottomEnd = 7.dp),
                )
                .padding(horizontal = 15.dp, vertical = 11.dp),
        ) {
            Text(
                text = msg.text,
                style = BbdTypography.bodyLarge.copy(fontSize = 15.5.sp, lineHeight = 21.sp),
                color = Color.White,
            )
        }
        Spacer(Modifier.height(5.dp))
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(end = 4.dp)) {
            Text(
                text = formatChatTime(msg.createdAt),
                style = BbdTypography.labelSmall,
                color = BbdColors.TextTertiary,
            )
            Spacer(Modifier.width(8.dp))
            Icon(
                painterResource(if (shown) R.drawable.ic_check else R.drawable.ic_clock),
                contentDescription = null,
                tint = if (shown) BbdColors.Success else BbdColors.Ice,
                modifier = Modifier.size(13.dp),
            )
            Spacer(Modifier.width(4.dp))
            Text(
                text = if (shown) "Показано" else "Доставлено",
                style = BbdTypography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                color = if (shown) BbdColors.Success else BbdColors.Ice,
            )
            if (shown) {
                Spacer(Modifier.width(6.dp))
                Text("· 120 сек", style = BbdTypography.labelSmall, color = BbdColors.TextTertiary)
            }
        }
    }
}

@Composable
private fun chatFieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = Color(0xFFC084FC),
    unfocusedBorderColor = Color(0x33FFFFFF),
    focusedTextColor = BbdColors.TextPrimary,
    unfocusedTextColor = BbdColors.TextPrimary,
    cursorColor = Color(0xFFC084FC),
    focusedContainerColor = Color(0x14FFFFFF),
    unfocusedContainerColor = Color(0x0AFFFFFF),
    focusedPlaceholderColor = BbdColors.TextTertiary,
    unfocusedPlaceholderColor = BbdColors.TextTertiary,
)

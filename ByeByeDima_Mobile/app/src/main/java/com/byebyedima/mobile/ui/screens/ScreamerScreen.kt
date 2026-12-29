package com.byebyedima.mobile.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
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
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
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
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.ScreamerInfo
import com.byebyedima.mobile.core.ScreamerPack
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.components.AccentIconTile
import com.byebyedima.mobile.ui.components.EmptyState
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.NightBackground
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.NightTag
import com.byebyedima.mobile.ui.components.Reveal
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.components.bounceClick
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdMono
import com.byebyedima.mobile.ui.theme.BbdTypography

/**
 * Screamer picker: choosing a card makes the PC play that screamer at 100 %
 * volume, fullscreen, and disappear by itself after a few seconds.
 */
@Composable
fun ScreamerScreen(
    connState: ConnectionUiState,
    onBack: () -> Unit,
    onOpenConnect: () -> Unit,
    onMessage: (String) -> Unit,
    vm: ScreamerViewModel = viewModel(),
) {
    val state by vm.state.collectAsStateWithLifecycle()
    val connected = connState.status == ConnectionStatus.CONNECTED
    val gridState = rememberLazyGridState()

    LaunchedEffect(connected) {
        vm.setConnected(connected)
        if (connected) vm.load()
    }

    NightBackground(modifier = Modifier.fillMaxSize(), accent = BbdColors.Blood, showMoon = false) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(4.dp))
            ScreenHeader(
                title = "Скример",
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
                            text = if (connected) "ПК готов" else "офлайн",
                            style = BbdTypography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                            color = if (connected) BbdColors.Mint else BbdColors.Coral,
                        )
                    }
                },
            )
            Spacer(Modifier.height(8.dp))

            NightPanel(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
                shape = RoundedCornerShape(22.dp),
                accent = BbdColors.Blood,
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 11.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    AccentIconTile(icon = R.drawable.ic_volume, accent = BbdColors.Blood, size = 40.dp, iconSize = 20.dp)
                    Spacer(Modifier.width(11.dp))
                    Column(Modifier.weight(1f)) {
                        Text(
                            "Звук ПК на максимум",
                            style = BbdTypography.titleSmall.copy(fontWeight = FontWeight.Bold),
                            color = BbdColors.Ivory,
                        )
                        Text(
                            "12 своих + 12 из сети · полный экран, исчезнет сам",
                            style = BbdTypography.labelSmall,
                            color = BbdColors.Muted,
                        )
                    }
                    Spacer(Modifier.width(8.dp))
                    NightTag(screamerCountLabel(state.items.size), BbdColors.Blood)
                }
            }

            if (!connected) {
                Spacer(Modifier.height(8.dp))
                NightPanel(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
                    shape = RoundedCornerShape(18.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 9.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("ПК не подключён", style = BbdTypography.labelMedium, color = BbdColors.Muted, modifier = Modifier.weight(1f))
                        GhostButton(
                            text = "Подключить",
                            onClick = onOpenConnect,
                            height = 36.dp,
                            icon = R.drawable.ic_wifi,
                        )
                    }
                }
            }

            AnimatedVisibility(
                visible = state.error != null,
                enter = fadeIn(tween(180)),
                exit = fadeOut(tween(140)),
            ) {
                val err = state.error
                if (err != null) {
                    InlineError(
                        text = err,
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
                    )
                }
            }
            Spacer(Modifier.height(6.dp))

            if (state.items.isEmpty()) {
                Column(
                    modifier = Modifier.fillMaxSize().padding(horizontal = 24.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center,
                ) {
                    EmptyState(
                        icon = R.drawable.ic_screamer,
                        title = "Нет скримеров",
                        subtitle = "Обновите приложение на телефоне и ПК.",
                        accent = BbdColors.Blood,
                    )
                }
            } else {
                LazyVerticalGrid(
                    columns = GridCells.Fixed(2),
                    state = gridState,
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 16.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    itemsIndexed(state.items, key = { _, item -> item.id }) { index, item ->
                        Reveal(index = index.coerceAtMost(7), distance = 16.dp, modifier = Modifier.fillMaxWidth()) {
                            ScreamerCard(
                                item = item,
                                index = index + 1,
                                triggering = state.triggeringId == item.id,
                                triggered = state.triggeredId == item.id,
                                enabled = connected && state.triggeringId == null,
                                onClick = {
                                    vm.trigger(item.id) { name ->
                                        onMessage("Скример «$name» запущен")
                                    }
                                },
                                modifier = Modifier.animateItem(),
                            )
                        }
                    }
                }
            }
        }
    }
}

private fun screamerCountLabel(n: Int): String {
    val mod10 = n % 10
    val mod100 = n % 100
    val word = when {
        mod10 == 1 && mod100 != 11 -> "вид"
        mod10 in 2..4 && mod100 !in 12..14 -> "вида"
        else -> "видов"
    }
    return "$n $word"
}

@Composable
private fun ScreamerCard(
    item: ScreamerInfo,
    index: Int,
    triggering: Boolean,
    triggered: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val interaction = remember { MutableInteractionSource() }
    val scale by animateFloatAsState(
        targetValue = if (triggered) 1.035f else 1f,
        animationSpec = spring(dampingRatio = 0.42f, stiffness = 420f),
        label = "screamer-pop",
    )
    val pulseTransition = rememberInfiniteTransition(label = "screamer-pulse")
    val pulse by pulseTransition.animateFloat(
        initialValue = 0.35f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(520), repeatMode = RepeatMode.Reverse),
        label = "screamer-pulse-v",
    )
    NightPanel(
        modifier = modifier
            .fillMaxWidth()
            .aspectRatio(0.82f)
            .graphicsLayer {
                scaleX = scale
                scaleY = scale
                alpha = if (enabled || triggering || triggered) 1f else 0.6f
            }
            .bounceClick(interaction, enabled = enabled || triggering, onClick = onClick),
        shape = RoundedCornerShape(20.dp),
        accent = if (triggered) BbdColors.Blood else null,
    ) {
        Column(Modifier.fillMaxSize()) {
            Box(modifier = Modifier.fillMaxWidth().weight(1f)) {
                Image(
                    painter = painterResource(ScreamerPack.res(item.id)),
                    contentDescription = item.name,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
                // Bottom gradient so the picture melts into the card body.
                Box(
                    modifier = Modifier
                        .align(Alignment.BottomCenter)
                        .fillMaxWidth()
                        .height(44.dp)
                        .background(Brush.verticalGradient(listOf(Color.Transparent, BbdColors.Ink2.copy(alpha = 0.92f))))
                )
                Box(
                    modifier = Modifier
                        .align(Alignment.TopStart)
                        .padding(8.dp)
                        .clip(RoundedCornerShape(8.dp))
                        .background(Color(0x9905080E))
                        .border(1.dp, BbdColors.Ivory.copy(alpha = 0.16f), RoundedCornerShape(8.dp))
                        .padding(horizontal = 6.dp, vertical = 3.dp),
                ) {
                    Text(
                        text = index.toString().padStart(2, '0'),
                        style = BbdTypography.labelSmall.copy(fontFamily = BbdMono, fontSize = 9.5.sp),
                        color = BbdColors.Ivory.copy(alpha = 0.82f),
                    )
                }
                if (item.source == "internet") {
                    Box(
                        modifier = Modifier
                            .align(Alignment.TopEnd)
                            .padding(8.dp)
                            .clip(RoundedCornerShape(8.dp))
                            .background(BbdColors.Blood.copy(alpha = 0.82f))
                            .border(1.dp, BbdColors.Ivory.copy(alpha = 0.22f), RoundedCornerShape(8.dp))
                            .padding(horizontal = 6.dp, vertical = 3.dp),
                    ) {
                        Text(
                            text = "ИЗ СЕТИ",
                            style = BbdTypography.labelSmall.copy(
                                fontFamily = BbdMono,
                                fontSize = 8.5.sp,
                                fontWeight = FontWeight.Bold,
                            ),
                            color = BbdColors.Ivory,
                        )
                    }
                }
                if (triggering) {
                    Box(
                        modifier = Modifier.matchParentSize().background(Color(0x6605080E)),
                        contentAlignment = Alignment.Center,
                    ) {
                        CircularProgressIndicator(color = BbdColors.Blood, strokeWidth = 2.4.dp, modifier = Modifier.size(26.dp))
                    }
                }
                if (triggered) {
                    Box(
                        modifier = Modifier.matchParentSize().background(BbdColors.Blood.copy(alpha = 0.22f + 0.18f * pulse)),
                        contentAlignment = Alignment.Center,
                    ) {
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(10.dp))
                                .background(BbdColors.Blood.copy(alpha = 0.92f))
                                .padding(horizontal = 10.dp, vertical = 5.dp),
                        ) {
                            Text(
                                "Запущен",
                                style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.Bold),
                                color = BbdColors.Ivory,
                            )
                        }
                    }
                }
            }
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text(
                        text = item.name,
                        style = BbdTypography.titleSmall.copy(fontWeight = FontWeight.Bold, fontSize = 14.5.sp),
                        color = BbdColors.Ivory,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Text(
                        text = String.format(java.util.Locale.US, "%.1f с", item.durationSec),
                        style = BbdTypography.labelSmall.copy(fontFamily = BbdMono, fontSize = 10.sp),
                        color = BbdColors.Dim,
                    )
                }
                Box(
                    modifier = Modifier
                        .size(22.dp)
                        .clip(CircleShape)
                        .background(BbdColors.Blood.copy(alpha = 0.16f))
                        .border(1.dp, BbdColors.Blood.copy(alpha = 0.45f), CircleShape),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(
                        painterResource(R.drawable.ic_screamer),
                        contentDescription = null,
                        tint = BbdColors.Blood,
                        modifier = Modifier.size(13.dp),
                    )
                }
            }
        }
    }
}

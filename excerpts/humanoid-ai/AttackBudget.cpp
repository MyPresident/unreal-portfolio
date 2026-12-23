// Humanoid enemy AI: how many enemies may press the player at once.
// Excerpt: it shows the logic and does not build on its own.

int32 UHCPressureSubsystem::GetAttackBudget(EHCAttackPool Pool) const
{
	const bool bMelee = Pool == EHCAttackPool::Melee;
	const int32 Console = bMelee ? CVarBudgetMelee.GetValueOnGameThread() : CVarBudgetRanged.GetValueOnGameThread();
	if (Console >= 0)
	{
		return FMath::Max(1, Console);
	}
	const int32 Room = bMelee ? RoomMeleeBudget : RoomRangedBudget;
	if (Room >= 0)
	{
		return FMath::Max(1, Room);
	}
	const UHCSettings* S = GetDefault<UHCSettings>();
	return FMath::Max(1, bMelee ? S->DefaultMeleeBudget : S->DefaultRangedBudget);
}

int32 UHCPressureSubsystem::CountAttackers(const AActor* Target, EHCAttackPool Pool) const
{
	if (!Target)
	{
		return 0;
	}
	const double Now = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0;
	int32 Count = 0;
	for (const FHCPressureGrant& G : Grants)
	{
		if (G.Pool == Pool && G.Target.Get() == Target && Now < G.ExpireTime && G.Requester.IsValid() && !UHCProjectBridge::IsDying(G.Requester.Get()))
		{
			++Count;
		}
	}
	return Count;
}

bool UHCPressureSubsystem::RequestHighPressure(AActor* Requester, AActor* Target, float Duration, int32 MaxConcurrent, float MinGap, int32 Tokens, FName Reason, FString& OutDenyReason,
	EHCAttackPool Pool)
{
	if (!Requester || !Target)
	{
		OutDenyReason = TEXT("no target");
		return false;
	}
	Cleanup();
	if (IsAttackBudgetEnabled())
	{
		const double BNow = GetWorld()->GetTimeSeconds();
		FHCPressureGrant* Own = nullptr;
		for (FHCPressureGrant& G : Grants)
		{
			if (G.Requester.Get() == Requester && BNow < G.ExpireTime)
			{
				Own = &G;
				break;
			}
		}
		if (Own && Own->Pool == Pool)
		{
			return true;
		}
		const int32 PoolIdx = Pool == EHCAttackPool::Melee ? 1 : 0;
		const TCHAR* PoolName = PoolIdx == 1 ? TEXT("melee") : TEXT("ranged");
		const int32 Budget = GetAttackBudget(Pool);
		const int32 InPool = CountAttackers(Target, Pool);
		if (InPool >= Budget)
		{
			OutDenyReason = FString::Printf(TEXT("%d/%d %s budget"), InPool, Budget, PoolName);
			return false;
		}
		const int32 DiffCap = FMath::Max(1, (int32)UHCProjectBridge::GetDifficultyValue(Requester, TEXT("MaxSimultaneousAttackers"), 99.0f));
		const int32 Total = CountHighPressure(Target) - ((Own && Own->Target.Get() == Target) ? 1 : 0);
		if (Total >= DiffCap)
		{
			OutDenyReason = FString::Printf(TEXT("%d/%d difficulty cap"), Total, DiffCap);
			return false;
		}
		if (const double* Last = LastPoolGrantTime[PoolIdx].Find(Target); Last && BNow - *Last < MinGap)
		{
			OutDenyReason = FString::Printf(TEXT("%s gap %.2fs < %.2fs"), PoolName, BNow - *Last, MinGap);
			return false;
		}
		const float CrossGap = GetDefault<UHCSettings>()->BudgetCrossPoolGap;
		if (const double* Last = LastPoolGrantTime[1 - PoolIdx].Find(Target); Last && BNow - *Last < CrossGap)
		{
			OutDenyReason = FString::Printf(TEXT("cross-pool gap %.2fs < %.2fs"), BNow - *Last, CrossGap);
			return false;
		}
		if (Own)
		{
			// A burst grant must not cover a melee lunge (or the other way round): move it to the new pool.
			if (Own->TokensReserved > 0 && Own->Target.IsValid())
			{
				UHCProjectBridge::ReturnAttackTokens(Own->Target.Get(), Own->TokensReserved);
			}
			Own->TokensReserved = 0;
			Own->Target = Target;
			Own->Pool = Pool;
			Own->Reason = Reason;
			Own->ExpireTime = BNow + Duration;
		}
		else
		{
			FHCPressureGrant& G = Grants.AddDefaulted_GetRef();
			G.Requester = Requester;
			G.Target = Target;
			G.ExpireTime = BNow + Duration;
			G.TokensReserved = 0;
			G.Reason = Reason;
			G.Pool = Pool;
		}
		LastPoolGrantTime[PoolIdx].Add(Target, BNow);
		LastGrantTimeByTarget.Add(Target, BNow);
		OutDenyReason.Reset();
		return true;
	}
	if (HasHighPressure(Requester))
	{
		return true;
	}
	const double Now = GetWorld()->GetTimeSeconds();
	const int32 Active = CountHighPressure(Target);
	if (Active >= MaxConcurrent)
	{
		OutDenyReason = FString::Printf(TEXT("%d/%d high-pressure attackers"), Active, MaxConcurrent);
		return false;
	}
	if (const double* Last = LastGrantTimeByTarget.Find(Target))
	{
		if (Now - *Last < MinGap)
		{
			OutDenyReason = FString::Printf(TEXT("gap %.2fs < %.2fs"), Now - *Last, MinGap);
			return false;
		}
	}
	if (!UHCProjectBridge::ReserveAttackTokens(Target, Tokens))
	{
		OutDenyReason = TEXT("player attack tokens exhausted");
		return false;
	}
	FHCPressureGrant& G = Grants.AddDefaulted_GetRef();
	G.Requester = Requester;
	G.Target = Target;
	G.ExpireTime = Now + Duration;
	G.TokensReserved = Tokens;
	G.Reason = Reason;
	G.Pool = Pool;
	LastGrantTimeByTarget.Add(Target, Now);
	OutDenyReason.Reset();
	return true;
}

bool UHCPressureSubsystem::RequestShooterSlot(AActor* Shooter, AActor* Target, int32 MaxShooters, bool bHighPressure, float MinStartGap)
{
	if (!Shooter || !Target || MaxShooters <= 0)
	{
		return true;
	}
	// Budget on: the ranged budget IS the shooter limit for every enemy that opted into one (no second cap to stack).
	const bool bBudget = IsAttackBudgetEnabled();
	if (bBudget)
	{
		MaxShooters = GetAttackBudget(EHCAttackPool::Ranged);
	}
	if (ShooterSlots.Num() > 32 && GetWorld())
	{
		const double Now = GetWorld()->GetTimeSeconds();
		for (auto It = ShooterSlots.CreateIterator(); It; ++It)
		{
			if (!It.Key().IsValid() || (It.Value().FreeAt > 0.0 && Now >= It.Value().FreeAt))
			{
				It.RemoveCurrent();
			}
		}
	}
	if (FShooterSlot* Own = ShooterSlots.Find(Shooter))
	{
		if (Own->FreeAt == 0.0 && Own->Target.Get() == Target)
		{
			return true;
		}
	}
	// strict cap; while a high-pressure grant is pending on the target, one slot is kept for it (light fire waits)
	// (budget on: only a pending RANGED grant keeps a slot free; a Blade's lunge does not hold the shooters back)
	const int32 PendingHigh = bBudget ? CountAttackers(Target, EHCAttackPool::Ranged) : CountHighPressure(Target);
	const int32 Limit = (!bHighPressure && PendingHigh > 0 && !HasHighPressure(Shooter)) ? MaxShooters - 1 : MaxShooters;
	if (CountShooters(Target) >= FMath::Max(Limit, 0))
	{
		return false;
	}
	// stagger: someone else just opened fire on this target, so this burst waits a beat
	const double Now = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0;
	if (MinStartGap > 0.0f)
	{
		if (const double* Last = LastBurstStartByTarget.Find(Target); Last && Now - *Last < MinStartGap)
		{
			return false;
		}
	}
	LastBurstStartByTarget.Add(Target, Now);
	FShooterSlot& Slot = ShooterSlots.FindOrAdd(Shooter);
	Slot.Target = Target;
	Slot.FreeAt = 0.0;
	return true;
}

bool UHCPressureSubsystem::IsSpotClaimed(const AActor* Requester, const FVector& Location, float Radius) const
{
	if (Radius <= 1.0f)
	{
		return false;
	}
	const float RadiusSq = Radius * Radius;
	for (const TPair<TWeakObjectPtr<AActor>, FVector>& Pair : Claims)
	{
		const AActor* Owner = Pair.Key.Get();
		if (!Owner || Owner == Requester || UHCProjectBridge::IsDying(Owner))
		{
			continue;
		}
		if (FVector::DistSquared2D(Pair.Value, Location) < RadiusSq)
		{
			return true;
		}
	}
	return false;
}

float UHCPressureSubsystem::GetCrowdPenalty(const AActor* Requester, const FVector& Location, float Radius) const
{
	if (Radius <= 1.0f)
	{
		return 0.0f;
	}
	float Penalty = 0.0f;
	for (const TPair<TWeakObjectPtr<AActor>, FVector>& Pair : Claims)
	{
		if (!Pair.Key.IsValid() || Pair.Key.Get() == Requester)
		{
			continue;
		}
		const float D = FVector::Dist2D(Pair.Value, Location);
		if (D < Radius)
		{
			Penalty += 1.0f - D / Radius;
		}
	}
	for (const TWeakObjectPtr<AHCAIController>& C : Controllers)
	{
		const APawn* Pawn = C.IsValid() ? C->GetPawn() : nullptr;
		if (!Pawn || Pawn == Requester)
		{
			continue;
		}
		const float D = FVector::Dist2D(Pawn->GetActorLocation(), Location);
		if (D < Radius)
		{
			Penalty += 0.6f * (1.0f - D / Radius);
		}
	}
	return Penalty;
}

float UHCPressureSubsystem::GetMeleeSlotAngle(const AActor* Requester, const AActor* Target, int32 SlotCount) const
{
	const UWorld* World = GetWorld();
	if (!World || !Requester || !Target || SlotCount < 2)
	{
		return 0.0f;
	}
	const double Now = World->GetTimeSeconds();
	TArray<FMeleeSlot>& Slots = MeleeSlots.FindOrAdd(Target);
	Slots.RemoveAll([Now](const FMeleeSlot& S) { return !S.Requester.IsValid() || Now - S.Time > 3.0 || UHCProjectBridge::IsDying(S.Requester.Get()); });
	const float Step = 360.0f / SlotCount;
	for (FMeleeSlot& S : Slots)
	{
		if (S.Requester.Get() == Requester)
		{
			S.Time = Now;
			return S.Slot * Step;
		}
	}
	// New claim: the free spot closest to the side this enemy is already on.
	const FVector D = (Requester->GetActorLocation() - Target->GetActorLocation()).GetSafeNormal2D();
	const float Bearing = FMath::RadiansToDegrees(FMath::Atan2(D.Y, D.X));
	int32 BestSlot = -1;
	float BestDiff = FLT_MAX;
	for (int32 i = 0; i < SlotCount; ++i)
	{
		if (Slots.ContainsByPredicate([i](const FMeleeSlot& S) { return S.Slot == i; }))
		{
			continue;
		}
		const float Diff = FMath::Abs(FMath::FindDeltaAngleDegrees(Bearing, i * Step));
		if (Diff < BestDiff)
		{
			BestDiff = Diff;
			BestSlot = i;
		}
	}
	if (BestSlot < 0)
	{
		BestSlot = FMath::RoundToInt(FMath::Fmod(Bearing + 360.0f, 360.0f) / Step) % SlotCount; // all taken: share
	}
	FMeleeSlot Claim;
	Claim.Requester = Requester;
	Claim.Slot = BestSlot;
	Claim.Time = Now;
	Slots.Add(Claim);
	return BestSlot * Step;
}

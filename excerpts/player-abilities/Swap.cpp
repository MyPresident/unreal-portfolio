// Player abilities: Swap. Trade places with the enemy under the crosshair, without ending up inside a wall.
// Excerpt: it shows the logic and does not build on its own.

APawn* UPlayerAbilitiesComponent::FindSwapTarget() const
{
	const UPlayerAbilitiesSettings* S = GetSettings();
	const APawn* Me = GetPawn();
	const APlayerController* PC = GetPlayerController();
	if (!Me || !PC || !PC->PlayerCameraManager)
	{
		return nullptr;
	}
	const FVector Eye = PC->PlayerCameraManager->GetCameraLocation();
	const FVector Forward = PC->PlayerCameraManager->GetCameraRotation().Vector();
	APawn* Best = nullptr;
	float BestScore = TNumericLimits<float>::Max();
	for (TActorIterator<APawn> It(GetWorld()); It; ++It)
	{
		APawn* Enemy = *It;
		if (Enemy == Me || !IsActiveEnemy(Enemy) || !CanSwapWith(Enemy))
		{
			continue;
		}
		const FVector ToEnemy = Enemy->GetActorLocation() - Eye;
		const float Distance = ToEnemy.Size();
		if (Distance > S->SwapRange || Distance < 1.0f)
		{
			continue;
		}
		float Radius = 0.0f;
		float Half = 0.0f;
		Enemy->GetSimpleCollisionCylinder(Radius, Half);
		// Degrees off the crosshair, less the enemy's own angular width: anything on the body scores <= 0.
		const float OffAngle = FMath::RadiansToDegrees(FMath::Acos(FMath::Clamp(FVector::DotProduct(ToEnemy / Distance, Forward), -1.0f, 1.0f)));
		const float Width = FMath::RadiansToDegrees(FMath::Atan2(Radius * 1.2f, Distance));
		const float Score = OffAngle - Width;
		if (Score > S->SwapAimAngle || Score >= BestScore || !HasLineOfSight(Eye, Enemy, Me))
		{
			continue;
		}
		Best = Enemy;
		BestScore = Score;
	}
	return Best;
}

bool UPlayerAbilitiesComponent::FindFreeSpot(const AActor* Actor, const AActor* Other, FVector& InOutLocation) const
{
	UWorld* World = GetWorld();
	float Radius = 0.0f;
	float Half = 0.0f;
	Actor->GetSimpleCollisionCylinder(Radius, Half);
	const UPrimitiveComponent* Root = Cast<UPrimitiveComponent>(Actor->GetRootComponent());
	const ECollisionChannel Channel = Root ? Root->GetCollisionObjectType() : ECC_Pawn;
	const FCollisionResponseParams Responses = Root ? FCollisionResponseParams(Root->GetCollisionResponseToChannels()) : FCollisionResponseParams::DefaultResponseParam;
	FCollisionQueryParams Query(SCENE_QUERY_STAT(PlayerAbilitySwapSpot), false, Actor);
	Query.AddIgnoredActor(Other); // the two are trading places
	const FCollisionShape Shape = FCollisionShape::MakeCapsule(FMath::Max(Radius - 2.0f, 5.0f), FMath::Max(Half - 2.0f, 10.0f));
	auto IsFree = [&](const FVector& P)
	{
		return !World->OverlapBlockingTestByChannel(P, FQuat::Identity, Channel, Shape, Query, Responses);
	};
	if (IsFree(InOutLocation))
	{
		return true;
	}
	for (const float Up : { 15.0f, 35.0f, 60.0f })
	{
		const FVector P = InOutLocation + FVector(0.0f, 0.0f, Up);
		if (IsFree(P))
		{
			InOutLocation = P;
			return true;
		}
	}
	for (const float Ring : { Radius, Radius * 2.0f, Radius * 3.0f })
	{
		for (int32 i = 0; i < 8; ++i)
		{
			const float A = i * UE_PI / 4.0f;
			const FVector P = InOutLocation + FVector(FMath::Cos(A) * Ring, FMath::Sin(A) * Ring, 10.0f);
			if (IsFree(P) && !World->LineTraceTestByChannel(InOutLocation, P, ECC_Visibility, Query))
			{
				InOutLocation = P;
				return true;
			}
		}
	}
	return false;
}

bool UPlayerAbilitiesComponent::DoSwap(APawn* Target)
{
	const UPlayerAbilitiesSettings* S = GetSettings();
	const double T = Now();
	SwapFireTime = -1.0;
	PendingSwapTarget.Reset();
	APawn* Me = GetPawn();
	if (!Me || !Target || !IsActiveEnemy(Target) || !CanSwapWith(Target))
	{
		Deny(EPlayerAbility::Swap, TEXT("target lost"));
		return false;
	}

	// Feet go where the other one's feet were.
	float MyRadius = 0.0f, MyHalf = 0.0f, TargetRadius = 0.0f, TargetHalf = 0.0f;
	Me->GetSimpleCollisionCylinder(MyRadius, MyHalf);
	Target->GetSimpleCollisionCylinder(TargetRadius, TargetHalf);
	const FVector MyStart = Me->GetActorLocation();
	const FVector TargetStart = Target->GetActorLocation();
	FVector MyDest = TargetStart + FVector(0.0f, 0.0f, MyHalf - TargetHalf + 2.0f);
	FVector TargetDest = MyStart + FVector(0.0f, 0.0f, TargetHalf - MyHalf + 2.0f);
	if (!FindFreeSpot(Me, Target, MyDest) || !FindFreeSpot(Target, Me, TargetDest))
	{
		Deny(EPlayerAbility::Swap, TEXT("no room"));
		return false;
	}

	APlayerController* PC = GetPlayerController();
	const FVector EyeOffset = PC && PC->PlayerCameraManager ? PC->PlayerCameraManager->GetCameraLocation() - MyStart : FVector(0.0f, 0.0f, MyHalf * 0.8f);

	// Stun first: it cancels the enemy's own root motion (a lunge would drag it back toward its old target).
	StunEnemy(Target, S->SwapStunSeconds);
	if (ACharacter* TargetCharacter = Cast<ACharacter>(Target))
	{
		if (UCharacterMovementComponent* Move = TargetCharacter->GetCharacterMovement())
		{
			Move->RemoveRootMotionSource(PAN::PushSource);
			Move->StopMovementImmediately();
		}
	}
	Target->SetActorLocation(TargetDest, false, nullptr, ETeleportType::TeleportPhysics);
	Target->SetActorRotation(FRotator(0.0f, (MyDest - TargetDest).Rotation().Yaw, 0.0f));
	Me->SetActorLocation(MyDest, false, nullptr, ETeleportType::TeleportPhysics);
	if (!S->bKeepVelocityOnSwap)
	{
		if (ACharacter* MeCharacter = Cast<ACharacter>(Me))
		{
			MeCharacter->GetCharacterMovement()->StopMovementImmediately();
		}
	}
	if (S->bFaceTargetAfterSwap && PC)
	{
		// the head (bone, after the enemy was moved + turned), so the first shot can be a headshot; else the chest as before
		FVector Aim = TargetDest + FVector(0.0f, 0.0f, TargetHalf * (S->bSwapAimAtHead ? S->SwapAimHeight : 0.35f));
		if (S->bSwapAimAtHead && !S->SwapAimBone.IsNone())
		{
			if (const ACharacter* TargetChar = Cast<ACharacter>(Target))
			{
				if (const USkeletalMeshComponent* TargetMesh = TargetChar->GetMesh())
				{
					if (TargetMesh->DoesSocketExist(S->SwapAimBone))
					{
						Aim = TargetMesh->GetSocketLocation(S->SwapAimBone);
					}
				}
			}
		}
		FRotator Look = (Aim - (MyDest + EyeOffset)).Rotation();
		Look.Roll = 0.0f;
		PC->SetControlRotation(Look);
	}
	if (S->bSwapStagger)
	{
		PlayStagger(Target);
	}

	PlayFeedback(S->SwapFeedback, MyStart);
	if (S->SwapFeedback.Effect)
	{
		SpawnEffect(this, S->SwapFeedback.Effect, TargetStart, S->SwapFeedback.EffectScale, S->EffectLifetime);
	}
	BeginCrit();
	SwapReadyAt = T + S->SwapCooldown;
	LastSwapTarget = Target;
	LastResult = FString::Printf(TEXT("swap: %s"), *Target->GetName());
	ScreenMessage(2, FString::Printf(TEXT("SWAP  crit x%.1f for %.1fs"), S->CritMultiplier, S->CritSeconds), FColor(255, 80, 80), 1.2f);
	UE_LOG(LogPlayerAbilities, Log, TEXT("Swap with %s: player %s -> %s"), *Target->GetName(), *MyStart.ToCompactString(), *MyDest.ToCompactString());
	PlayAbilitySlowMo(S->SwapSlowMoDilation, S->SwapSlowMoSeconds);
	OnAbilityUsed.Broadcast(EPlayerAbility::Swap);
	return true;
}

// Player abilities: temporary boosts on values that other systems also write.
// If something else changes the value during a boost, that becomes the new base and is what comes back.
// Excerpt: it shows the logic and does not build on its own.

struct FScaledMember
{
	TWeakObjectPtr<UObject> Object;
	FName Member;
	double Mult = 1.0;
	double Base = 0.0;
	double Applied = 0.0;
	bool bApplied = false;
};

void UPlayerAbilitiesComponent::ApplyScaled(FScaledMember& S)
{
	UObject* Object = S.Object.Get();
	double Current = 0.0;
	if (!Object || !UHCProjectBridge::GetNumberMember(Object, S.Member, Current))
	{
		return;
	}
	if (S.bApplied && FMath::IsNearlyEqual(Current, S.Applied, 1.0e-6 * FMath::Max(1.0, FMath::Abs(S.Applied))))
	{
		return; // still our value
	}
	// First frame, or the Blueprint wrote the member itself (weapon switch, perk): that value is the new base.
	S.Base = Current;
	UHCProjectBridge::SetNumberMember(Object, S.Member, S.Base * S.Mult);
	UHCProjectBridge::GetNumberMember(Object, S.Member, S.Applied); // read back: float members round
	S.bApplied = true;
}

void UPlayerAbilitiesComponent::RestoreScaled(FScaledMember& S)
{
	UObject* Object = S.Object.Get();
	double Current = 0.0;
	if (S.bApplied && Object && UHCProjectBridge::GetNumberMember(Object, S.Member, Current)
		&& FMath::IsNearlyEqual(Current, S.Applied, 1.0e-6 * FMath::Max(1.0, FMath::Abs(S.Applied))))
	{
		UHCProjectBridge::SetNumberMember(Object, S.Member, S.Base);
	}
	S.bApplied = false;
}

void UPlayerAbilitiesComponent::RetargetScaled(FScaledMember& S, UObject* NewObject)
{
	if (S.Object.Get() == NewObject)
	{
		return;
	}
	RestoreScaled(S);
	S.Object = NewObject;
	S.bApplied = false;
}

void UPlayerAbilitiesComponent::BeginOverclock()
{
	const UPlayerAbilitiesSettings* S = GetSettings();
	APawn* Pawn = GetPawn();
	OverclockStartAt = -1.0;
	OverclockEnd = Now() + S->OverclockDuration;
	OverclockExtended = 0.0f;
	OverclockFlinchAt.Reset();

	auto Init = [](FScaledMember& M, UObject* Object, FName Member, double Mult)
	{
		M = FScaledMember();
		M.Object = Object;
		M.Member = Member;
		M.Mult = Mult;
	};
	Init(OcFireRate, Pawn, PAN::FireRate, 1.0 / FMath::Max(S->FireRateMult, 0.01f));
	Init(OcShotCooldown, GetHeldWeapon(), PAN::ShotCooldown, 1.0 / FMath::Max(S->FireRateMult, 0.01f));
	Init(OcReload, Pawn, PAN::ReloadSpeed, S->ReloadSpeedMult);
	Init(OcRunSpeed, Pawn, PAN::RunSpeed, S->MoveSpeedMult);
	UpdateOverclock(0.0f);

	if (S->OverclockLoop)
	{
		OverclockLoopAudio = UGameplayStatics::SpawnSound2D(this, S->OverclockLoop, S->OverclockLoopVolume);
	}
	PlayFeedback(S->OverclockStartFeedback, GetOwner()->GetActorLocation());
	ScreenMessage(1, TEXT("OVERCLOCK"), FColor(255, 170, 60), 1.0f);
	UE_LOG(LogPlayerAbilities, Log, TEXT("Overclock on for %.1fs"), S->OverclockDuration);
}
